import numpy as np
import pytest

from credit_risk import vault_demo
from credit_risk.data import FEATURES
from credit_risk.vault import AccessDenied, TamperedData, VaultStore, new_master_key


@pytest.fixture
def lenders(credit, tmp_path):
    return vault_demo.set_up(tmp_path, credit, rows_each=900)


def test_each_lender_reads_only_its_own_customers(lenders):
    store, keys = lenders
    tables = {org: store.open(org, keys[org]).get_table("customers") for org in keys}
    assert all(len(t) == 900 for t in tables.values())
    assert not tables["lender-a"].equals(tables["lender-b"])
    for org in keys:
        for other in keys:
            if other != org:
                with pytest.raises(AccessDenied):
                    store.open(other, keys[org])


@pytest.mark.parametrize("attack", vault_demo.ATTACKS.values(), ids=lambda f: f.__name__)
def test_attacks_are_blocked_and_leave_the_vaults_working(lenders, attack):
    store, keys = lenders
    blocked, _ = attack(store, keys, "lender-a", "lender-b")
    assert blocked
    for org in keys:
        v = store.open(org, keys[org])
        assert len(v.get_table("customers")) == 900 and v.audit.is_intact()


def test_nothing_readable_or_secret_on_disk(credit, tmp_path):
    master = new_master_key()
    store = VaultStore(tmp_path, master)
    access_key = store.create("lender-a")
    store.open("lender-a", access_key).put("note", b"customer owes 12345")
    on_disk = b"".join(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
    assert b"owes" not in on_disk and access_key.encode() not in on_disk and master not in on_disk


def test_same_vault_file_cannot_be_renamed(tmp_path):
    store = VaultStore(tmp_path, new_master_key())
    v = store.open("lender-a", store.create("lender-a"))
    v.put("old", b"x")
    v.path("new").write_bytes(v.path("old").read_bytes())
    with pytest.raises(TamperedData):
        v.get("new")


def test_wrong_master_key_opens_nothing(tmp_path):
    key = VaultStore(tmp_path, new_master_key()).create("lender-a")
    with pytest.raises(TamperedData):
        VaultStore(tmp_path, new_master_key()).open("lender-a", key)


@pytest.mark.parametrize("name", ["../lender-b", "a/b", "a\\b", "..", "", "A", "a\n"])
def test_names_cannot_escape_the_folder(tmp_path, name):
    store = VaultStore(tmp_path, new_master_key())
    with pytest.raises(ValueError):
        store.create(name)
    v = store.open("lender-a", store.create("lender-a"))
    with pytest.raises(ValueError):
        v.put(name, b"x")


def test_refused_attempt_is_logged_for_the_victim(lenders):
    store, keys = lenders
    vault_demo.steal_with_own_key(store, keys, "lender-a", "lender-b")
    last = store.open("lender-b", keys["lender-b"]).audit.entries()[-2]      # -1 is this open
    assert last["action"] == "open vault" and last["allowed"] is False


def test_destroying_the_key_locks_the_data_for_good(lenders):
    store, keys = lenders
    v = store.open("lender-a", keys["lender-a"])
    v.destroy_key()
    with pytest.raises(AccessDenied):
        store.open("lender-a", keys["lender-a"])
    with pytest.raises(TamperedData):
        v.get("customers")
    assert len(store.open("lender-b", keys["lender-b"]).get_table("customers")) == 900


def test_own_model_round_trips(lenders, credit):
    store, keys = lenders
    v = store.open("lender-a", keys["lender-a"])
    trained = vault_demo.train_own_model(v)
    p = vault_demo.load_own_model(v).predict(credit[FEATURES])
    assert np.allclose(p, trained.predict(credit[FEATURES])) and 0 <= p.min() and p.max() <= 1
