"""Join one customer to one bank, with the customer's yes, on top of the separate vaults.

- A bank keeps each customer's file locked in its own vault. File names are numbers, so they give no names away.
- Nobody can open a customer's dashboard until that customer says yes to that bank.
- The yes ends after 90 days, and the customer can take it back at any time.
- The customer gets a random key of their own. It opens their own dashboard and nobody else's.
- Every look at a dashboard, and every refused one, goes into the bank's sealed security log.

The bank holds the key to its own vault, so the yes is enforced by this code and shown by the log, not by the
encryption itself. SECURITY.md says more. All the people here are made up.
"""
import hmac
import json
import secrets
from datetime import date, timedelta

import pandas as pd

from .data import BILLS, PAY_STATUS, PAYMENTS
from .vault import AccessDenied, OrgVault, VaultStore, _hash, new_master_key

BANKS = {"bank-a": "Bank A", "bank-b": "Bank B", "bank-c": "Bank C"}
DAYS = 90
USES = [("💳", "how full your card is"), ("📅", "if you pay on time"), ("🪙", "how much you pay back")]

# Made-up people. Each list runs from April to September: share of the limit used, and months late.
PEOPLE = {
    "c101": dict(name="Asha", face="👩🏽", limit=200000, used=[.30, .25, .28, .22, .20, .18], paid=1.0, late=[0, 0, 0, 0, 0, 0]),
    "c102": dict(name="Rohan", face="👨🏽", limit=80000, used=[.55, .62, .70, .78, .86, .93], paid=.08, late=[0, 0, 0, 0, 1, 2]),
    "c103": dict(name="Meera", face="👵🏽", limit=150000, used=[.50, .52, .49, .55, .51, .50], paid=.5, late=[0, 0, 0, 0, 0, 0]),
    "c104": dict(name="Kabir", face="🧔🏽", limit=50000, used=[.90, .95, .97, .99, .98, .99], paid=.03, late=[2, 2, 2, 2, 2, 2]),
    "c105": dict(name="Zoya", face="👩🏻", limit=60000, used=[.40, .45, .60, .58, .66, .70], paid=.2, late=[0, 0, 1, 0, 0, 0]),
    "c106": dict(name="Dev", face="👦🏽", limit=30000, used=[.20, .35, .50, .64, .72, .80], paid=.1, late=[0, 0, 0, 0, 0, 1]),
}
START = {"bank-a": ["c101", "c102"], "bank-b": ["c103", "c104"], "bank-c": []}


def to_row(person: dict) -> pd.Series:
    """The columns the model reads, newest month first."""
    bills = [person["limit"] * u for u in reversed(person["used"])]
    status = [-1 if late == 0 and person["paid"] == 1 else late for late in reversed(person["late"])]    # -1: paid in full
    return pd.Series({"LIMIT_BAL": person["limit"], **dict(zip(PAY_STATUS, status)), **dict(zip(BILLS, bills)),
                      **dict(zip(PAYMENTS, [b * person["paid"] for b in bills]))}, dtype=float)


def set_up(root, master_key: bytes | None = None) -> tuple[VaultStore, dict[str, str]]:
    """Three banks, each with its own vault and access key. Two of them already have customers."""
    store = VaultStore(root, master_key or new_master_key())
    keys = {bank: store.create(bank) for bank in BANKS}
    for bank, people in START.items():
        vault = store.open(bank, keys[bank])
        for who in people:
            save_customer(vault, who)
    return store, keys


def save_customer(vault: OrgVault, who: str):
    vault.put(who, json.dumps(PEOPLE[who]).encode())


def customers(vault: OrgVault) -> list[str]:
    """The customer numbers in this vault. They can be read without opening any file."""
    return sorted(p.stem for p in vault.folder.glob("c*.locked"))


def read_customer(vault: OrgVault, who: str) -> dict:
    return json.loads(vault.get(who))


# ---------- the customer's yes ----------
def _link(vault: OrgVault, who: str) -> dict | None:
    name = f"yes-{who}"
    return json.loads(vault.get(name)) if vault.path(name).exists() else None


def say_yes(vault: OrgVault, who: str, today: date | None = None) -> str:
    """Record the customer's yes in the bank's vault. Returns the customer's own key, shown only once."""
    if not vault.path(who).exists():
        raise ValueError("This bank has no such customer")
    key = secrets.token_urlsafe(32)
    until = (today or date.today()) + timedelta(days=DAYS)
    vault.put(f"yes-{who}", json.dumps({"key": _hash(key), "until": until.isoformat()}).encode())
    return key


def say_stop(vault: OrgVault, who: str, key: str):
    """Only the customer can take the yes back, with their own key."""
    link = _link(vault, who)
    if link is None or not hmac.compare_digest(link["key"], _hash(key)):
        vault.audit.add(f"stop sharing {who}", False)
        raise AccessDenied("Only this customer can do that")
    vault.path(f"yes-{who}").unlink()
    vault.audit.add(f"stop sharing {who}", True)


def open_dashboard(vault: OrgVault, who: str, key: str | None = None, today: date | None = None) -> dict:
    """The customer's file and the last day of their yes. The bank passes no key; a customer passes their own."""
    link = _link(vault, who)
    viewer = "bank" if key is None else "customer"
    ok = (link is not None and (today or date.today()) <= date.fromisoformat(link["until"])
          and (key is None or hmac.compare_digest(link["key"], _hash(key))))
    vault.audit.add(f"{viewer} opens dashboard {who}", ok)
    if not ok:
        raise AccessDenied("The customer has not said yes, or the yes has ended")
    return dict(person=read_customer(vault, who), until=date.fromisoformat(link["until"]))
