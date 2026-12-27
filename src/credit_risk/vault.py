"""A separate, encrypted data vault for each organization.

- Every organization has its own random data key. Files are encrypted with AES-256-GCM.
- The data key is itself encrypted ("wrapped") with a master key that the caller supplies and that is never
  written to the vault folder. This two-step pattern is called envelope encryption.
- Each file is bound to its organization and its name, so a file copied into another vault will not open.
- An organization proves who it is with a random access key. Only its hash is stored.
- Every action, including refused ones, goes into an audit log where each line depends on the one before.

What this does not cover is listed in SECURITY.md.
"""
import hashlib
import hmac
import io
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

NONCE_BYTES = 12
NAME_RULE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")     # no dots or slashes, so a name can never leave its folder


class AccessDenied(Exception):
    """Wrong organization or access key. The message never says which one was wrong."""


class TamperedData(Exception):
    """The file was changed, belongs to another vault, or was locked with another key."""


def new_master_key() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def _check_name(name: str) -> str:
    if not NAME_RULE.fullmatch(name):
        raise ValueError("Use 1-64 lowercase letters, digits, - or _")
    return name


def _lock(key: bytes, data: bytes, label: str) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, data, label.encode())


def _unlock(key: bytes, blob: bytes, label: str) -> bytes:
    try:
        return AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], label.encode())
    except (InvalidTag, ValueError) as err:
        raise TamperedData("This file cannot be opened with this organization's key") from err


def _hash(access_key: str) -> str:
    # A plain hash is enough because access keys are 256 random bits, not passwords people choose
    return hashlib.sha256(access_key.encode()).hexdigest()


class VaultStore:
    """All vaults under one folder. Holds the master key in memory only."""

    def __init__(self, root: Path, master_key: bytes):
        self.root = Path(root)
        self._master = master_key

    def _dir(self, org: str) -> Path:
        return self.root / _check_name(org)

    def create(self, org: str) -> str:
        """Make a vault and return its access key. This is the only time the access key is shown."""
        folder = self._dir(org)
        folder.mkdir(parents=True)                      # fails if the organization already exists
        access_key = secrets.token_urlsafe(32)
        data_key = AESGCM.generate_key(bit_length=256)
        (folder / "key.wrapped").write_bytes(_lock(self._master, data_key, f"{org}|data-key"))
        (folder / "access.sha256").write_text(_hash(access_key))
        AuditLog(folder, data_key).add("create vault", True)
        return access_key

    def open(self, org: str, access_key: str) -> "OrgVault":
        folder = self._dir(org)
        if not (folder / "key.wrapped").exists():
            raise AccessDenied("Unknown organization or wrong access key")
        data_key = _unlock(self._master, (folder / "key.wrapped").read_bytes(), f"{org}|data-key")
        ok = hmac.compare_digest((folder / "access.sha256").read_text(), _hash(access_key))
        AuditLog(folder, data_key).add("open vault", ok)
        if not ok:
            raise AccessDenied("Unknown organization or wrong access key")
        return OrgVault(org, folder, data_key)


class OrgVault:
    """One organization's open vault. It only holds that organization's key."""

    def __init__(self, org: str, folder: Path, data_key: bytes):
        self.org = org
        self.folder = folder
        self._key = data_key
        self.audit = AuditLog(folder, data_key)

    def path(self, name: str) -> Path:
        return self.folder / f"{_check_name(name)}.locked"

    def put(self, name: str, data: bytes):
        self.path(name).write_bytes(_lock(self._key, data, f"{self.org}|{name}"))
        self.audit.add(f"save {name}", True)

    def get(self, name: str) -> bytes:
        try:
            data = _unlock(self._key, self.path(name).read_bytes(), f"{self.org}|{name}")
        except TamperedData:
            self.audit.add(f"read {name}", False)
            raise
        self.audit.add(f"read {name}", True)
        return data

    def put_table(self, name: str, df: pd.DataFrame):
        self.put(name, df.to_csv(index=False).encode())

    def get_table(self, name: str) -> pd.DataFrame:
        return pd.read_csv(io.BytesIO(self.get(name)))

    def destroy_key(self):
        """Delete the only copy of the data key. The locked files stay on disk but can never be opened again."""
        (self.folder / "key.wrapped").unlink()
        self._key = b""


class AuditLog:
    """Each line carries a seal made from its content, the previous seal and a key only this vault has."""

    def __init__(self, folder: Path, data_key: bytes):
        self.path = folder / "audit.jsonl"
        self._key = HKDF(hashes.SHA256(), 32, salt=None, info=b"audit-log").derive(data_key)

    def _seal(self, entry: dict, previous: str) -> str:
        body = json.dumps([previous, entry["time"], entry["action"], entry["allowed"]])
        return hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def add(self, action: str, allowed: bool):
        past = self.entries()
        entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "action": action, "allowed": allowed}
        entry["seal"] = self._seal(entry, past[-1]["seal"] if past else "")
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")

    def is_intact(self) -> bool:
        """False if any line was edited, reordered or removed from the middle."""
        previous = ""
        for entry in self.entries():
            if not hmac.compare_digest(entry["seal"], self._seal(entry, previous)):
                return False
            previous = entry["seal"]
        return True
