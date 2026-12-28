"""Saved banks come back with the right code, and mean nothing to anyone without it.

Runs on SQLite. Set TEST_DATABASE_URL to run the same tests on a real, empty Postgres database.
"""
import os
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from test_game import keys, pytestmark, start, tap  # noqa: F401  (start is a fixture)

from credit_risk import connect, saves
from credit_risk.vault import TamperedData, VaultStore, new_master_key


@pytest.fixture
def url(tmp_path):
    address = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    db = saves.Saves(address)
    yield address
    saves.meta.drop_all(db.db)
    db.db.dispose()


@pytest.fixture
def saved(url, tmp_path):
    db, folder, master = saves.Saves(url), tmp_path / "banks", new_master_key()
    _, bank_keys = connect.set_up(folder, master)
    code, version = db.create(folder, {"note": "hello"})
    yield dict(db=db, folder=folder, master=master, keys=bank_keys, code=code, version=version)
    db.db.dispose()


def test_a_save_comes_back_whole(saved, tmp_path):
    visit, version = saved["db"].read(saved["code"].lower().replace("-", " "), tmp_path / "again")
    assert visit == {"note": "hello"} and version == saved["version"]
    vault = VaultStore(tmp_path / "again", saved["master"]).open("bank-a", saved["keys"]["bank-a"])
    assert connect.read_customer(vault, "c101")["name"] == "Asha" and vault.audit.is_intact()


def test_the_database_shows_no_names_keys_or_code(saved):
    with saved["db"].db.connect() as c:
        rows = str(c.execute(sa.select(saves.SAVES)).all()) + str([(r.name, bytes(r.locked_data)) for r in c.execute(sa.select(saves.FILES))])
    for secret in ("Asha", "hello", saved["code"], saved["code"].replace("-", ""), saved["keys"]["bank-a"], "create vault"):
        assert secret not in rows


@pytest.mark.parametrize("code", ["", "ABCD", "ABCD-EFGH-JKLM-NPQR", "' OR 1=1 --"])
def test_a_wrong_code_opens_nothing(saved, tmp_path, code):
    with pytest.raises(saves.NoSuchSave):
        saved["db"].read(code, tmp_path / "again")


def test_a_changed_or_moved_file_is_refused(saved, tmp_path):
    F = saves.FILES
    with saved["db"].db.begin() as c:
        other = c.scalar(sa.select(F.c.locked_data).where(F.c.name == "bank-b/c103.locked"))
        c.execute(F.update().where(F.c.name == "bank-a/c101.locked").values(locked_data=other))
    with pytest.raises(TamperedData):
        saved["db"].read(saved["code"], tmp_path / "again")


def test_an_old_copy_cannot_overwrite_a_newer_one(saved):
    db = saved["db"]
    newer = db.write(saved["code"], saved["version"], saved["folder"], {"note": "phone"})
    with pytest.raises(saves.ChangedElsewhere):
        db.write(saved["code"], saved["version"], saved["folder"], {"note": "laptop"})
    assert db.read(saved["code"], saved["folder"]) == ({"note": "phone"}, newer)


def test_a_save_that_is_too_big_changes_nothing(saved):
    (saved["folder"] / "bank-a" / "big.locked").write_bytes(b"x" * saves.MAX_BYTES)
    with pytest.raises(saves.SavesFull):
        saved["db"].write(saved["code"], saved["version"], saved["folder"], {})
    (saved["folder"] / "bank-a" / "big.locked").unlink()
    assert saved["db"].read(saved["code"], saved["folder"])[1] == saved["version"]


def test_delete_and_clean_up(saved, tmp_path):
    db, now = saved["db"], datetime.now(timezone.utc)
    db.clear_old(now + timedelta(days=89))
    db.read(saved["code"], tmp_path / "a")
    second, _ = db.create(saved["folder"], {})
    db.delete(second)
    db.read(saved["code"], tmp_path / "b")                      # deleting one save leaves the others
    db.clear_old(now + timedelta(days=91))
    with pytest.raises(saves.NoSuchSave):
        db.read(saved["code"], tmp_path / "c")
    with db.db.connect() as c:
        assert not c.execute(sa.select(saves.FILES)).all()


# ---------- in the app ----------
def test_no_save_box_without_a_database(start, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert not keys(start("bank"), "save_")


def test_connect_save_and_carry_on_elsewhere(start, monkeypatch, url):  # noqa: F811
    monkeypatch.setenv("DATABASE_URL", url)
    laptop = start("bank")
    tap(laptop, "save_start")
    for key in ("key_other", "key_mine"):
        tap(laptop, key)
    code = laptop.session_state["save"]["code"]
    for key in ("add_c105", "to_connect", "who_c105", "say_yes", "see"):      # saved without another tap
        tap(laptop, key)

    phone = start("dashboard")
    assert not phone.session_state["panels"]["links"] if "panels" in phone.session_state else True
    phone.text_input(key="typed_code").set_value(code.lower().replace("-", " "))
    tap(phone, "save_open")
    assert phone.session_state["save"]["code"] == code
    assert "Zoya" in " ".join(m.value for m in phone.markdown)

    tap(phone, "stop")                                        # the customer stops sharing on the phone
    tap(laptop, "as_bank")                                    # the laptop still shows an old copy
    assert not laptop.session_state["panels"]["links"] and "newer" in " ".join(m.value for m in laptop.markdown)
    tap(laptop, "save_delete")
    phone.run()
    tap(phone, "nav_bank")
    tap(phone, "add_c106")
    assert "save" not in phone.session_state


def test_the_app_keeps_working_when_the_database_is_down(start, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'no' / 'such' / 'folder.db').as_posix()}")
    at = start("bank")
    tap(at, "save_start")
    assert "reach the saved data right now" in " ".join(m.value for m in at.markdown)
    tap(at, "key_other")
