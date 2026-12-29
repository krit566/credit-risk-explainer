"""Banks and customers can only reach what is theirs, both through the app's functions and with the raw database in hand.

Runs on SQLite. Set TEST_DATABASE_URL to run the same tests on a real, empty Postgres database.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from test_game import keys, pytestmark, said, start, tap  # noqa: F401  (start is a fixture)

from credit_risk import accounts as acc
from credit_risk.accounts import FILES, Problem
from credit_risk.vault import AccessDenied, TamperedData

PASS = "mango river lamp"


@pytest.fixture
def url(tmp_path):
    address = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    db = acc.Accounts(address)
    yield address
    acc.meta.drop_all(db.db)
    db.db.dispose()


@pytest.fixture
def town(url):
    """Two banks. Rohan and Asha belong to the first one, Meera to the second."""
    db = acc.Accounts(url)
    t = SimpleNamespace(db=db, one=db.new_bank("Bank One", PASS), two=db.new_bank("Bank Two", PASS))
    t.rohan = db.new_customer(db.add_person(t.one, "c102"), "rohan", PASS)
    t.asha = db.new_customer(db.add_person(t.one, "c101"), "asha", PASS)
    t.meera = db.new_customer(db.add_person(t.two, "c103"), "meera", PASS)
    t.file = {p["who"]: p["id"] for b in (t.one, t.two) for p in db.people(b)}
    yield t
    db.db.dispose()


def raw(t, who):
    with t.db.db.connect() as c:
        return c.execute(sa.select(FILES).where(FILES.c.id == t.file[who])).one()


def test_each_side_sees_only_its_own(town):
    db = town.db
    assert [p["who"] for p in db.people(town.one)] == ["c101", "c102"] and [p["who"] for p in db.people(town.two)] == ["c103"]
    assert [db.my_file(m)["person"]["name"] for m in (town.rohan, town.asha, town.meera)] == ["Rohan", "Asha", "Meera"]
    for call in (lambda: db.people(town.rohan), lambda: db.my_file(town.one), lambda: db.say_yes(town.one),
                 lambda: db.bank_opens(town.rohan, town.file["c102"]), lambda: db.add_person(town.rohan, "c104")):
        with pytest.raises(AccessDenied):
            call()


def test_a_bank_needs_the_yes_of_its_own_customer(town):
    db, f = town.db, town.file["c102"]
    with pytest.raises(AccessDenied):
        db.bank_opens(town.one, f)
    db.say_yes(town.rohan)
    assert db.bank_opens(town.one, f)["person"]["name"] == "Rohan"
    for bank, who in ((town.two, "c102"), (town.one, "c101"), (town.one, "c103")):
        with pytest.raises(AccessDenied):
            db.bank_opens(bank, town.file[who])
    db.say_stop(town.rohan)
    with pytest.raises(AccessDenied):
        db.bank_opens(town.one, f)
    actions = [(x["action"], x["allowed"]) for x in reversed(db.my_file(town.rohan)["looks"])]
    assert actions == [("bank opened the dashboard", False), ("you said yes", True), ("bank opened the dashboard", True),
                       ("you stopped sharing", True), ("bank opened the dashboard", False)]


def test_a_yes_ends_after_90_days(town, monkeypatch):
    db, f, now = town.db, town.file["c102"], datetime.now(timezone.utc)
    db.say_yes(town.rohan)
    monkeypatch.setattr(acc, "_now", lambda: now + timedelta(days=89))
    db.bank_opens(town.one, f)
    monkeypatch.setattr(acc, "_now", lambda: now + timedelta(days=90, minutes=5))
    with pytest.raises(AccessDenied):
        db.bank_opens(town.one, f)
    assert not db.my_file(town.rohan)["shared"]


def test_the_locks_hold_even_with_the_whole_database(town):
    """A bank that skips the app and reads the table directly still has no key without a yes, or after a stop."""
    row = raw(town, "c102")
    assert row.key_bank is None
    for account in (town.one, town.two, town.asha):
        with pytest.raises(TamperedData):
            acc._open_seal(account["private"], bytes(row.key_customer), f"{row.id}|customer")
    town.db.say_yes(town.rohan)
    row = raw(town, "c102")
    old = acc._open_seal(town.one["private"], bytes(row.key_bank), f"{row.id}|bank")
    assert json.loads(acc._unlock(old, bytes(row.locked_file), f"{row.id}|file"))["name"] == "Rohan"
    with pytest.raises(TamperedData):
        acc._open_seal(town.two["private"], bytes(row.key_bank), f"{row.id}|bank")
    town.db.say_stop(town.rohan)
    row = raw(town, "c102")
    assert row.key_bank is None
    with pytest.raises(TamperedData):                              # the lock was changed, so the old key is useless
        acc._unlock(old, bytes(row.locked_file), f"{row.id}|file")
    assert town.db.my_file(town.rohan)["person"]["name"] == "Rohan"


def test_the_database_shows_no_passwords_codes_or_files(town):
    code = town.db.add_person(town.one, "c106")
    with town.db.db.connect() as c:
        dump = b"".join(bytes(v) if isinstance(v, (bytes, memoryview)) else str(v).encode()
                        for t in acc.meta.sorted_tables for r in c.execute(sa.select(t)) for v in r)
    for secret in (PASS, code, code.replace("-", ""), "Rohan", "Dev", "limit", "c102"):
        assert secret.encode() not in dump, secret
    for account in (town.one, town.rohan):
        assert account["private"] not in dump


def test_five_wrong_passwords_close_the_door_for_a_while(town, monkeypatch):
    db, now = town.db, datetime.now(timezone.utc)
    for _ in range(5):
        with pytest.raises(Problem, match="Wrong name or password"):
            db.sign_in("bank", "Bank One", "not the password")
    with pytest.raises(Problem, match="Too many"):
        db.sign_in("bank", "Bank One", PASS)
    db.sign_in("bank", "Bank Two", PASS)                           # others are not affected
    monkeypatch.setattr(acc, "_now", lambda: now + timedelta(minutes=6))
    assert db.sign_in("bank", "  bank   ONE ", PASS)["id"] == town.one["id"]


@pytest.mark.parametrize("kind, name, password", [("customer", "Bank One", PASS), ("bank", "nobody here", PASS), ("bank", "' OR 1=1 --", PASS),
                                                  ("bank", "Bank One", ""), ("bank", "Bank One", PASS.upper()), ("bank", "Bank One", PASS * 100)])
def test_wrong_sign_ins_all_sound_the_same(town, kind, name, password):
    with pytest.raises(Problem, match="^Wrong name or password.$"):
        town.db.sign_in(kind, name, password)


@pytest.mark.parametrize("name, password", [("ab", PASS), ("<b>bank</b>", PASS), ("x" * 31, PASS), ("bank one", PASS), ("Bank Three", "short"),
                                            ("Bank Three", "password12345"), ("Bank Three", "aaaaaaaaaaaaaa"), ("Bank Three", "my bank three!")])
def test_weak_passwords_and_bad_names_are_refused(town, name, password):
    with pytest.raises(Problem):
        town.db.new_bank(name, password)


def test_a_code_works_once_and_for_seven_days(town, monkeypatch):
    db, now = town.db, datetime.now(timezone.utc)
    code = town.db.add_person(town.one, "c104")
    with pytest.raises(Problem):
        db.new_customer("AAAA-BBBB-CCCC-DDDD", "kabir", PASS)
    db.new_customer(code.lower().replace("-", " "), "kabir", PASS)     # the failed try did not use up the name
    with pytest.raises(Problem):
        db.new_customer(code, "someone else", PASS)
    late = db.add_person(town.one, "c105")
    monkeypatch.setattr(acc, "_now", lambda: now + timedelta(days=7, minutes=5))
    with pytest.raises(Problem):
        db.new_customer(late, "zoya", PASS)


def test_removing_and_joining_again(town):
    db = town.db
    db.remove_person(town.two, town.file["c102"])                  # not theirs, so nothing happens
    assert db.my_file(town.rohan)
    db.remove_person(town.one, town.file["c102"])
    assert db.my_file(town.rohan) is None
    code = db.add_person(town.two, "c102")
    with pytest.raises(Problem):
        db.join(town.asha, code)                                   # she already has a bank
    db.join(town.rohan, code)
    assert db.my_file(town.rohan)["bank"] == "Bank Two"


def test_deleting_accounts_and_clean_up(town):
    db, now = town.db, datetime.now(timezone.utc)
    with pytest.raises(Problem):
        db.delete_account(town.one, "wrong password")
    db.delete_account(town.asha, PASS)
    assert [p["who"] for p in db.people(town.one)] == ["c102"]
    with pytest.raises(acc.SignedOut):
        db.my_file(town.asha)
    db.delete_account(town.one, PASS)
    assert db.my_file(town.rohan) is None and db.my_file(town.meera)
    db.clear_old(now + timedelta(days=91))
    with db.db.connect() as c:
        assert not [r for t in acc.meta.sorted_tables for r in c.execute(sa.select(t))]


# ---------- in the app ----------
def fill(at, **boxes):
    for key, value in boxes.items():
        at.text_input(key=key).set_value(value)


def test_no_door_without_a_database(start, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert not keys(start(), "door_signin")


def test_a_bank_and_a_customer_each_get_their_own_page(start, monkeypatch, url):  # noqa: F811
    monkeypatch.setenv("DATABASE_URL", url)
    bank = start()
    for key in ("door_signin", "kind_bank", "new_yes"):
        tap(bank, key)
    fill(bank, sign_name="Lotus Bank", sign_password="short")
    tap(bank, "sign_send")
    assert "10 letters" in said(bank) and "me" not in bank.session_state
    fill(bank, sign_name="Lotus Bank", sign_password=PASS)
    tap(bank, "sign_send")
    assert "Lotus Bank" in said(bank)
    tap(bank, "add_c102")
    code = bank.code[0].value

    rohan = start("signin")
    for key in ("kind_customer", "new_yes"):
        tap(rohan, key)
    fill(rohan, sign_code=code, sign_name="rohan", sign_password=PASS)
    tap(rohan, "sign_send")
    assert "Lotus Bank wants to see" in said(rohan) and not keys(rohan, "file_")
    tap(rohan, "say_no")
    assert "can't see this" in said(rohan) and "out of 900" in said(rohan)
    bank.run()
    assert "has not said yes" in said(bank) and "out of 900" not in said(bank)
    tap(rohan, "say_yes")
    bank.run()
    tap(bank, "open_file")
    assert "Rohan may need help" in said(bank) and "said yes" in said(bank)
    tap(rohan, "boost")
    assert "looked 1 time " in said(rohan)
    tap(rohan, "stop")
    bank.run()
    assert "has not said yes" in said(bank) and "may need help" not in said(bank)

    tap(rohan, "sign_out")
    assert "me" not in rohan.session_state and "Rohan" not in said(rohan)
    for key in ("kind_customer", "new_no"):
        tap(rohan, key)
    fill(rohan, sign_name="rohan", sign_password="wrong password")
    tap(rohan, "sign_send")
    assert "Wrong name or password" in said(rohan)
    fill(rohan, sign_name="rohan", sign_password=PASS)
    tap(rohan, "sign_send")
    assert "Rohan" in said(rohan)
    rohan.session_state["last_tap"] = time.time() - 3600
    tap(rohan, "say_yes")                                          # a tap after an hour away signs out and changes nothing
    assert "signed you out" in said(rohan) and "me" not in rohan.session_state
    bank.run()
    assert "has not said yes" in said(bank)

    fill(bank, close_password=PASS)
    tap(bank, "close_send")
    assert "Your account is deleted" in said(bank) and "me" not in bank.session_state


def test_sign_in_says_so_when_the_database_is_down(start, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'no' / 'folder.db').as_posix()}")
    at = start("signin")
    for key in ("kind_bank", "new_no"):
        tap(at, key)
    fill(at, sign_name="Lotus Bank", sign_password=PASS)
    tap(at, "sign_send")
    assert "reach the accounts right now" in said(at)
