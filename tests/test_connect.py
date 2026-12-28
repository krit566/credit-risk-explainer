"""The customer's yes: nobody sees a dashboard without it, and it opens one dashboard only."""
from datetime import date, timedelta

import pytest

from credit_risk import connect
from credit_risk.vault import AccessDenied

TODAY = date(2027, 1, 1)


@pytest.fixture
def banks(tmp_path):
    store, keys = connect.set_up(tmp_path)
    return {b: store.open(b, keys[b]) for b in connect.BANKS}


def test_no_dashboard_without_a_yes(banks):
    a = banks["bank-a"]
    with pytest.raises(AccessDenied):
        connect.open_dashboard(a, "c101")
    assert a.audit.entries()[-1] | {"seal": 0, "time": 0} == {"action": "bank opens dashboard c101", "allowed": False, "seal": 0, "time": 0}


def test_a_yes_opens_that_dashboard_for_both_sides_only(banks):
    a = banks["bank-a"]
    asha, rohan = connect.say_yes(a, "c101", TODAY), connect.say_yes(a, "c102", TODAY)
    assert connect.open_dashboard(a, "c101", today=TODAY)["person"]["name"] == "Asha"
    assert connect.open_dashboard(a, "c101", asha, TODAY)["person"]["name"] == "Asha"
    with pytest.raises(AccessDenied):
        connect.open_dashboard(a, "c101", rohan, TODAY)              # another customer's key
    with pytest.raises(AccessDenied):
        connect.open_dashboard(banks["bank-b"], "c101", asha, TODAY)  # another bank


def test_a_yes_ends_after_90_days(banks):
    a = banks["bank-a"]
    key = connect.say_yes(a, "c101", TODAY)
    connect.open_dashboard(a, "c101", key, TODAY + timedelta(days=90))
    for k in (key, None):
        with pytest.raises(AccessDenied):
            connect.open_dashboard(a, "c101", k, TODAY + timedelta(days=91))


def test_only_the_customer_can_stop_sharing(banks):
    a = banks["bank-a"]
    key = connect.say_yes(a, "c101", TODAY)
    with pytest.raises(AccessDenied):
        connect.say_stop(a, "c101", "wrong")
    connect.say_stop(a, "c101", key)
    for k in (key, None):
        with pytest.raises(AccessDenied):
            connect.open_dashboard(a, "c101", k, TODAY)
    assert a.audit.is_intact()


def test_a_bank_cannot_connect_someone_elses_customer(banks):
    with pytest.raises(ValueError):
        connect.say_yes(banks["bank-b"], "c101", TODAY)


def test_names_and_keys_are_not_readable_on_disk(banks, tmp_path):
    key = connect.say_yes(banks["bank-a"], "c101", TODAY)
    for f in tmp_path.rglob("*"):
        assert "asha" not in f.name.lower()
        if f.is_file():
            assert b"Asha" not in f.read_bytes() and key.encode() not in f.read_bytes()
