"""Walk through the bank, connect and dashboard panels the way a visitor does."""
import pytest
from test_game import keys, pytestmark, said, start, tap  # noqa: F401  (start is a fixture)


def test_bank_shows_one_step_at_a_time(start):  # noqa: F811
    at = start("bank")
    assert keys(at, "key_") == ["key_other"] and not keys(at, "add_") and "Asha" not in said(at)
    tap(at, "key_other")
    assert "Wrong key" in said(at) and "Asha" not in said(at) and keys(at, "key_") == ["key_mine"]
    tap(at, "key_mine")
    assert "Asha" in said(at) and keys(at, "add_") == ["add_c105", "add_c106"]
    tap(at, "add_c105")
    assert keys(at, "to_connect") and "Asha" not in said(at)
    tap(at, "bank_bank-c")                        # an empty bank starts by adding a customer
    assert not keys(at, "key_")
    tap(at, "add_c106")
    assert not keys(at, "add_") and keys(at, "to_connect")
    assert at.session_state["visited"] == ["bank"]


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
    if keys(at, "boost"):
        tap(at, "boost")
        assert "If you do this" in said(at)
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
