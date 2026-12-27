"""Three made-up lenders with separate vaults, their own models, and four break-in attempts to try on them.

The customers are random, non-overlapping samples of the UCI data. The lenders are not real companies.
"""
import json
from pathlib import Path

import lightgbm as lgb
import pandas as pd

from . import models
from .data import FEATURES, SEED, TARGET
from .vault import AccessDenied, TamperedData, VaultStore, new_master_key

LENDERS = {"lender-a": "Lender A", "lender-b": "Lender B", "lender-c": "Lender C"}
ROWS_EACH = 5000


def set_up(root: Path, train: pd.DataFrame, rows_each: int = ROWS_EACH):
    """Give each lender its own customers in its own vault. Returns the store and the access keys."""
    store = VaultStore(root, new_master_key())
    keys = {}
    shuffled = train.sample(frac=1, random_state=SEED)
    for i, org in enumerate(LENDERS):
        keys[org] = store.create(org)
        part = shuffled.iloc[i * rows_each:(i + 1) * rows_each]
        store.open(org, keys[org]).put_table("customers", part[FEATURES + [TARGET]])
    return store, keys


def train_own_model(vault) -> lgb.Booster:
    """Train on this lender's customers only and keep the model locked in the same vault.
    Saved as LightGBM text, because loading a pickle from an untrusted file can run code."""
    gbm = models.fit(models.make_gbm(), vault.get_table("customers"))
    vault.put("model", gbm.booster_.model_to_string().encode())
    return load_own_model(vault)


def load_own_model(vault) -> lgb.Booster:
    return lgb.Booster(model_str=vault.get("model").decode())


# ---------- break-in attempts: each returns (blocked, what happened) and leaves the vaults as they were ----------
def steal_with_own_key(store, keys, attacker, victim):
    """Use one lender's access key on another lender's vault."""
    try:
        store.open(victim, keys[attacker])
    except AccessDenied:
        return True, "The access key was refused, and the attempt is now in the victim's audit log."
    return False, "The vault opened."


def swap_files(store, keys, attacker, victim):
    """Copy another lender's locked file into your own vault and open it with your own key."""
    mine, theirs = store.open(attacker, keys[attacker]), store.open(victim, keys[victim])
    original = mine.path("customers").read_bytes()
    try:
        mine.path("customers").write_bytes(theirs.path("customers").read_bytes())
        mine.get("customers")
    except TamperedData:
        return True, "The copied file is locked with a different key, so it stayed unreadable."
    finally:
        mine.path("customers").write_bytes(original)
    return False, "The copied file opened."


def change_one_byte(store, keys, attacker, victim):
    """Quietly alter one byte of the victim's locked customer file."""
    theirs = store.open(victim, keys[victim])
    original = theirs.path("customers").read_bytes()
    changed = bytearray(original)
    changed[len(changed) // 2] ^= 1
    try:
        theirs.path("customers").write_bytes(bytes(changed))
        theirs.get("customers")
    except TamperedData:
        return True, "The change was detected and the file was refused."
    finally:
        theirs.path("customers").write_bytes(original)
    return False, "The changed file was accepted."


def rewrite_history(store, keys, attacker, victim):
    """Edit the victim's audit log so its first event looks like a refused one."""
    log = store.open(victim, keys[victim]).audit
    original = log.path.read_bytes()
    lines = log.entries()
    lines[0]["allowed"] = not lines[0]["allowed"]
    try:
        log.path.write_text("\n".join(json.dumps(line) for line in lines) + "\n")
        intact = log.is_intact()
    finally:
        log.path.write_bytes(original)
    if intact:
        return False, "The edited log looked genuine."
    return True, "The seals no longer match, so the edit shows up."


ATTACKS = {
    "Use my key on their vault": steal_with_own_key,
    "Copy their file into my vault": swap_files,
    "Change one byte of their data": change_one_byte,
    "Edit their audit log": rewrite_history,
}
