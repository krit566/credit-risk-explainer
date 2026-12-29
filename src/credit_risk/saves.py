"""Keep a visitor's banks in a database, so they are still there on the next visit or on another device.

This is for the practice panels, where one visitor plays both sides. Real sign-ins are in accounts.py.
The visitor gets a random save code, and that code is the only way back in:
- The database row is found by a value made from the code, and every file is locked with a key made from the code.
- The code itself is never stored, so whoever can read the database can read nothing in it. A lost code cannot be replaced.

Works with any Postgres address (the hosted app uses Neon). The tests also run it on SQLite.
"""
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sqlalchemy as sa
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .vault import TamperedData, _lock, _unlock

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # 32 signs, without I, O, 0 and 1, which look alike
CODE_LENGTH = 16                                  # 32^16 possible codes (80 bits)
KEEP_DAYS = 90
MAX_BYTES = 1_000_000                             # for one save
MAX_SAVES = 5000                                  # together these limits protect the free database
FILE_RULE = re.compile(r"visit|bank-[a-z]/[a-z0-9_-]+\.[a-z0-9]+")

meta = sa.MetaData()
SAVES = sa.Table("saves", meta, sa.Column("id", sa.String(64), primary_key=True), sa.Column("version", sa.Integer, nullable=False),
                 sa.Column("used", sa.DateTime(timezone=True), nullable=False))
FILES = sa.Table("save_files", meta, sa.Column("save_id", sa.String(64), sa.ForeignKey("saves.id"), primary_key=True),
                 sa.Column("name", sa.String(100), primary_key=True), sa.Column("locked_data", sa.LargeBinary, nullable=False))


class NoSuchSave(Exception):
    """The code is wrong, or the save was deleted."""


class ChangedElsewhere(Exception):
    """Another device saved first."""


class SavesFull(Exception):
    """This save, or the whole database, has reached its limit."""


def new_code() -> str:
    return tidy("".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH)))


def tidy(code: str) -> str:
    """The code as it was first shown, however the visitor typed it."""
    letters = re.sub(r"[^A-Z0-9]", "", code.upper())
    if len(letters) != CODE_LENGTH:
        raise NoSuchSave("Not a save code")
    return "-".join(letters[i:i + 4] for i in range(0, CODE_LENGTH, 4))


def _from_code(code: str) -> tuple[str, bytes]:
    """The row's id and the key, both made from the code. Neither one gives the other away."""
    letters = tidy(code).replace("-", "")
    make = lambda use: HKDF(hashes.SHA256(), 32, salt=None, info=use).derive(letters.encode())  # noqa: E731
    return make(b"save-id").hex(), make(b"save-key")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def connect_to(url: str) -> sa.Engine:
    options = {}
    if re.match(r"postgres(ql)?://", url):
        url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)
        # The host puts a quiet database to sleep, so old connections are checked before use.
        # Prepared statements are off because pooled addresses do not support them.
        options = dict(pool_pre_ping=True, pool_size=3, connect_args=dict(connect_timeout=15, prepare_threshold=None))
    return sa.create_engine(url, hide_parameters=True, **options)


class Saves:
    def __init__(self, url: str):
        self.db = connect_to(url)
        meta.create_all(self.db)

    def create(self, folder: Path, visit: dict) -> tuple[str, int]:
        """Start a new save. Returns its code, shown to the visitor only, and its version."""
        self.clear_old()
        with self.db.begin() as c:
            if c.scalar(sa.select(sa.func.count()).select_from(SAVES)) >= MAX_SAVES:
                raise SavesFull
            code = new_code()
            c.execute(SAVES.insert().values(id=_from_code(code)[0], version=0, used=_now()))
            return code, self._write(c, code, 0, folder, visit)

    def write(self, code: str, version: int, folder: Path, visit: dict) -> int:
        with self.db.begin() as c:
            return self._write(c, code, version, folder, visit)

    def _write(self, c, code: str, version: int, folder: Path, visit: dict) -> int:
        """Replace the save in one step: everything is written, or nothing is."""
        save_id, key = _from_code(code)
        files = {f.relative_to(folder).as_posix(): f.read_bytes() for f in sorted(Path(folder).rglob("*")) if f.is_file()}
        files["visit"] = json.dumps(visit).encode()
        if sum(map(len, files.values())) > MAX_BYTES:
            raise SavesFull
        done = c.execute(SAVES.update().where(SAVES.c.id == save_id, SAVES.c.version == version)
                         .values(version=version + 1, used=_now()))
        if done.rowcount != 1:
            raise ChangedElsewhere
        c.execute(FILES.delete().where(FILES.c.save_id == save_id))
        c.execute(FILES.insert(), [dict(save_id=save_id, name=n, locked_data=_lock(key, d, f"{save_id}|{n}")) for n, d in files.items()])
        return version + 1

    def read(self, code: str, folder: Path) -> tuple[dict, int]:
        """Put the saved files back into an empty folder. Returns the visit and its version."""
        save_id, key = _from_code(code)
        with self.db.begin() as c:
            version = c.scalar(sa.select(SAVES.c.version).where(SAVES.c.id == save_id).with_for_update())
            if version is None:
                raise NoSuchSave
            rows = c.execute(sa.select(FILES.c.name, FILES.c.locked_data).where(FILES.c.save_id == save_id)).all()
            c.execute(SAVES.update().where(SAVES.c.id == save_id).values(used=_now()))
        files = {}
        for name, data in rows:
            if not FILE_RULE.fullmatch(name):
                raise TamperedData("Unexpected file name in the database")
            files[name] = _unlock(key, bytes(data), f"{save_id}|{name}")
        visit = json.loads(files.pop("visit"))
        for name, data in files.items():
            path = Path(folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return visit, version

    def delete(self, code: str):
        self._delete(SAVES.c.id == _from_code(code)[0])

    def clear_old(self, today: datetime | None = None):
        """Saves nobody has opened for 90 days are deleted."""
        self._delete(SAVES.c.used < (today or _now()) - timedelta(days=KEEP_DAYS))

    def _delete(self, which):
        with self.db.begin() as c:
            c.execute(FILES.delete().where(FILES.c.save_id.in_(sa.select(SAVES.c.id).where(which))))
            c.execute(SAVES.delete().where(which))
