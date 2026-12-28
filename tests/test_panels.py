"""Walk through the bank, connect and dashboard panels the way a visitor does."""
import pytest
from test_game import keys, pytestmark, start, tap  # noqa: F401  (start is a fixture)


def said(at):
    return " ".join(m.value for m in at.markdown)


def test_bank_locks_files_and_refuses_the_wrong_key(start):  # noqa: F811
    at = start("bank")
    assert "Asha" not in said(at) and "No. 101" in said(at)
    tap(at, "key_other")
    assert "fit!" in said(at) and "Asha" not in said(at)
    tap(at, "key_mine")
    assert "Asha" in said(at)
    tap(at, "bank_bank-c")
    assert not keys(at, "key_")
    for who in ("c105", "c106"):
        tap(at, f"add_{who}")
    assert not keys(at, "add_") and "No. 105" in said(at)


@pytest.mark.parametrize("bank, who, good", [("bank-a", "c101", True), ("bank-a", "c102", False),
                                              ("bank-b", "c103", True), ("bank-b", "c104", False)])
def test_connect_then_both_sides_see_the_dashboard(start, bank, who, good):  # noqa: F811
    at = start("dashboard")
    tap(at, "to_connect")                         # nobody is connected yet
    tap(at, f"ask_{bank}")
    tap(at, f"who_{who}")
    tap(at, "say_no")
    assert not at.session_state["panels"]["links"]
    tap(at, "say_yes")
    tap(at, "see")
    assert at.session_state["page"] == "dashboard" and "out of 900" in said(at) and "looked 0 times" in said(at)
    tap(at, "as_bank")
    assert ("✅ YES" in said(at)) == good
    tap(at, "as_customer")
    assert "looked 1 time " in said(at)
    tap(at, "stop")
    assert "Nobody is connected" in said(at)


def test_two_customers_can_be_connected(start):  # noqa: F811
    at = start("connect")
    for bank, who in (("bank-a", "c101"), ("bank-b", "c104")):
        for key in (f"ask_{bank}", f"who_{who}", "say_yes", "see", "nav_connect"):
            tap(at, key)
            if key == "nav_connect":
                while not keys(at, "ask_"):
                    tap(at, "back")
    tap(at, "nav_dashboard")
    tap(at, "open_c101")
    assert "Asha" in said(at)
