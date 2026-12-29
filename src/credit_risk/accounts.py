"""Separate sign-ins: a bank sees only its own customers, and a customer sees only their own file.

What each side can open is decided by keys as well as by checks in this code:
- Every account has a key pair. The private half is locked with the account's password, which is never stored.
- A customer's file is locked with its own random key. That key exists only in sealed copies: first for whoever holds the
  invite code, then for the customer.
- When the customer says yes, a copy of the file's key is sealed for their bank. Without it, the bank cannot open the file.
- When the customer stops, that copy is deleted and the file is locked again with a new key.

Passwords go through scrypt. Five wrong ones in a row close the account's door for five minutes.
All the people are made up. SECURITY.md lists what this does not cover.
"""
import json
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from threading import Semaphore

import sqlalchemy as sa
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .connect import DAYS, PEOPLE
from .saves import KEEP_DAYS, NoSuchSave, connect_to, new_code, tidy
from .vault import AccessDenied, TamperedData, _lock, _unlock

KINDS = ("bank", "customer")
MIN_PASSWORD, MAX_PASSWORD = 10, 200
TRIES, WAIT = 5, timedelta(minutes=5)
INVITE_DAYS = 7
MAX_ACCOUNTS = 3000                       # protects the free database
MAX_LOOKS = 200                           # newest lines kept for each file
EASY = ("password", "qwerty", "12345678", "11111111", "iloveyou", "letmein", "creditquest", "abcdefgh")
_one_at_a_time = Semaphore(2)             # each password check needs 32 MB of memory

meta = sa.MetaData()
_time = sa.DateTime(timezone=True)
ACCOUNTS = sa.Table(
    "accounts", meta, sa.Column("id", sa.String(32), primary_key=True), sa.Column("kind", sa.String(10), nullable=False),
    sa.Column("lookup", sa.String(60), nullable=False), sa.Column("name", sa.String(60), nullable=False),
    sa.Column("salt", sa.LargeBinary, nullable=False), sa.Column("public", sa.LargeBinary, nullable=False),
    sa.Column("locked_private", sa.LargeBinary, nullable=False), sa.Column("fails", sa.Integer, nullable=False),
    sa.Column("wait_until", _time), sa.Column("used", _time, nullable=False), sa.UniqueConstraint("kind", "lookup"))
FILES = sa.Table(
    "customer_files", meta, sa.Column("id", sa.String(32), primary_key=True),
    sa.Column("bank_id", sa.String(32), sa.ForeignKey("accounts.id"), nullable=False, index=True),
    sa.Column("customer_id", sa.String(32), sa.ForeignKey("accounts.id"), unique=True),
    sa.Column("about", sa.LargeBinary, nullable=False),               # who this is, sealed for the bank
    sa.Column("locked_file", sa.LargeBinary, nullable=False),
    sa.Column("invite_id", sa.String(64), unique=True), sa.Column("invite_until", _time), sa.Column("key_invite", sa.LargeBinary),
    sa.Column("key_customer", sa.LargeBinary), sa.Column("key_bank", sa.LargeBinary), sa.Column("yes_until", _time))
LOOKS = sa.Table(
    "looks", meta, sa.Column("id", sa.Integer, primary_key=True), sa.Column("file_id", sa.String(32), nullable=False, index=True),
    sa.Column("time", _time, nullable=False), sa.Column("action", sa.String(40), nullable=False), sa.Column("allowed", sa.Boolean, nullable=False))


class Problem(Exception):
    """Something the visitor can fix. The message is written for them."""


class SignedOut(Exception):
    """This account no longer exists."""


# ---------- locks ----------
def _password_key(password: str, salt: bytes) -> bytes:
    with _one_at_a_time:
        return Scrypt(salt=salt, length=32, n=2**15, r=8, p=3).derive(unicodedata.normalize("NFKC", password).encode())


def _shared_key(secret: bytes, sender: bytes, receiver: bytes, label: str) -> bytes:
    return HKDF(hashes.SHA256(), 32, salt=None, info=b"seal|" + sender + receiver + label.encode()).derive(secret)


def _seal(public: bytes, data: bytes, label: str) -> bytes:
    """Lock data so that only the owner of this public key can open it."""
    once = X25519PrivateKey.generate()
    sender = once.public_key().public_bytes_raw()
    secret = once.exchange(X25519PublicKey.from_public_bytes(public))
    return sender + _lock(_shared_key(secret, sender, public, label), data, label)


def _open_seal(private: bytes, blob: bytes, label: str) -> bytes:
    mine = X25519PrivateKey.from_private_bytes(private)
    secret = mine.exchange(X25519PublicKey.from_public_bytes(blob[:32]))
    return _unlock(_shared_key(secret, blob[:32], mine.public_key().public_bytes_raw(), label), blob[32:], label)


def _from_invite(code: str) -> tuple[str, bytes]:
    try:
        letters = tidy(code).replace("-", "").encode()
    except NoSuchSave:
        raise Problem("That code doesn't work. Check each letter.") from None
    make = lambda use: HKDF(hashes.SHA256(), 32, salt=None, info=use).derive(letters)  # noqa: E731
    return make(b"invite-id").hex(), make(b"invite-key")


# ---------- names and passwords ----------
def _clean_name(name: str) -> str:
    name = " ".join(unicodedata.normalize("NFKC", name).split())
    if not 3 <= len(name) <= 30 or not all(c in " _.-" or unicodedata.category(c)[0] in "LMN" for c in name):
        raise Problem("Pick a name with 3 to 30 letters or numbers.")
    return name


def _check_password(password: str, name: str):
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise Problem(f"Use {MIN_PASSWORD} letters or more for the password.")
    low = password.casefold()
    if len(set(low)) < 5 or name.casefold() in low or any(e in low for e in EASY):
        raise Problem("That password is easy to guess. Try three random words.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(t: datetime | None) -> datetime | None:
    return t.replace(tzinfo=timezone.utc) if t and t.tzinfo is None else t      # SQLite forgets the time zone


class Accounts:
    """Every method takes `me`, the signed-in account from sign_in(), and only ever touches that account's own rows."""

    def __init__(self, url: str):
        self.db = connect_to(url)
        meta.create_all(self.db)

    # ---------- signing in ----------
    def _create(self, c, kind: str, name: str, password: str) -> dict:
        name = _clean_name(name)
        _check_password(password, name)
        if c.scalar(sa.select(sa.func.count()).select_from(ACCOUNTS)) >= MAX_ACCOUNTS:
            raise Problem("There is no room for new accounts right now.")
        me, salt, private = secrets.token_hex(16), secrets.token_bytes(16), X25519PrivateKey.generate()
        row = dict(id=me, kind=kind, lookup=name.casefold(), name=name, salt=salt, public=private.public_key().public_bytes_raw(),
                   locked_private=_lock(_password_key(password, salt), private.private_bytes_raw(), f"{me}|private"), fails=0, used=_now())
        try:
            c.execute(ACCOUNTS.insert().values(**row))
        except sa.exc.IntegrityError:
            raise Problem("That name is taken. Try another.") from None
        return dict(id=me, kind=kind, name=name, private=private.private_bytes_raw())

    def new_bank(self, name: str, password: str) -> dict:
        self.clear_old()
        with self.db.begin() as c:
            return self._create(c, "bank", name, password)

    def new_customer(self, code: str, name: str, password: str) -> dict:
        """An invite code from a bank is the only way to become a customer. The account and the code go together or not at all."""
        self.clear_old()
        _from_invite(code)
        with self.db.begin() as c:
            me = self._create(c, "customer", name, password)
            self._join(c, me, code)
            return me

    def sign_in(self, kind: str, name: str, password: str) -> dict:
        wrong = Problem("Wrong name or password.")
        lookup = " ".join(unicodedata.normalize("NFKC", name).split()).casefold()
        password = password[:MAX_PASSWORD + 1]
        now = _now()
        with self.db.begin() as c:
            row = c.execute(sa.select(ACCOUNTS).where(ACCOUNTS.c.kind == kind, ACCOUNTS.c.lookup == lookup).with_for_update()).first()
            if row and _utc(row.wait_until) and _utc(row.wait_until) > now:
                raise Problem("Too many wrong tries. Wait 5 minutes.")
            if row:                                   # the try is counted before the password is checked, so tries sent together all count
                full = row.fails + 1 >= TRIES
                c.execute(ACCOUNTS.update().where(ACCOUNTS.c.id == row.id)
                          .values(fails=0 if full else row.fails + 1, wait_until=now + WAIT if full else None))
        key = _password_key(password, row.salt if row else bytes(16))      # the same work for a name that doesn't exist
        if not row:
            raise wrong
        try:
            private = _unlock(key, bytes(row.locked_private), f"{row.id}|private")
        except TamperedData:
            raise wrong from None
        with self.db.begin() as c:
            c.execute(ACCOUNTS.update().where(ACCOUNTS.c.id == row.id).values(fails=0, wait_until=None, used=now))
        return dict(id=row.id, kind=row.kind, name=row.name, private=private)

    def delete_account(self, me: dict, password: str):
        """Asks for the password again. A bank's customer files go with it; a customer takes their own file along."""
        self.sign_in(me["kind"], me["name"], password)
        with self.db.begin() as c:
            self._delete(c, ACCOUNTS.c.id == me["id"])

    # ---------- the bank ----------
    @staticmethod
    def _check(c, me: dict, kind: str):
        if me["kind"] != kind:
            raise AccessDenied("Wrong kind of account")
        if not c.scalar(sa.select(ACCOUNTS.c.id).where(ACCOUNTS.c.id == me["id"], ACCOUNTS.c.kind == kind)):
            raise SignedOut

    def people(self, me: dict) -> list[dict]:
        """This bank's customers: who they are, and whether each is waiting, private or shared."""
        with self.db.connect() as c:
            self._check(c, me, "bank")
            rows = c.execute(sa.select(FILES).where(FILES.c.bank_id == me["id"])).all()
        out = []
        for r in rows:
            about = json.loads(_open_seal(me["private"], bytes(r.about), f"{r.id}|about"))
            state = "waiting" if r.customer_id is None else "shared" if self._shared(r) else "private"
            out.append(dict(id=r.id, who=about["who"], state=state, code=about["code"] if state == "waiting" else None))
        return sorted(out, key=lambda p: p["who"])

    @staticmethod
    def _shared(row) -> bool:
        return row.key_bank is not None and _utc(row.yes_until) >= _now()

    def add_person(self, me: dict, who: str) -> str:
        """Lock a new customer's file. Its key is sealed for the invite code, not for the bank."""
        if who in [p["who"] for p in self.people(me)]:
            raise Problem("You already have this customer.")
        file_id, file_key, code = secrets.token_hex(16), AESGCM.generate_key(bit_length=256), new_code()
        invite_id, invite_key = _from_invite(code)
        with self.db.begin() as c:
            self._check(c, me, "bank")
            public = c.scalar(sa.select(ACCOUNTS.c.public).where(ACCOUNTS.c.id == me["id"]))
            c.execute(FILES.insert().values(
                id=file_id, bank_id=me["id"], about=_seal(bytes(public), json.dumps(dict(who=who, code=code)).encode(), f"{file_id}|about"),
                locked_file=_lock(file_key, json.dumps(PEOPLE[who]).encode(), f"{file_id}|file"),
                invite_id=invite_id, invite_until=_now() + timedelta(days=INVITE_DAYS), key_invite=_lock(invite_key, file_key, f"{file_id}|invite")))
        return code

    def remove_person(self, me: dict, file_id: str):
        with self.db.begin() as c:
            self._check(c, me, "bank")
            self._delete_files(c, sa.and_(FILES.c.id == file_id, FILES.c.bank_id == me["id"]))

    def bank_opens(self, me: dict, file_id: str) -> dict:
        """A customer's file, only while that customer's yes lasts. Every try is written down for the customer to see."""
        with self.db.begin() as c:
            self._check(c, me, "bank")
            row = c.execute(sa.select(FILES).where(FILES.c.id == file_id, FILES.c.bank_id == me["id"])).first()
            ok = row is not None and self._shared(row)
            if row is not None:
                self._look(c, file_id, "bank opened the dashboard", ok)
        if not ok:
            raise AccessDenied("The customer has not said yes, or the yes has ended")
        file_key = _open_seal(me["private"], bytes(row.key_bank), f"{file_id}|bank")
        return dict(person=json.loads(_unlock(file_key, bytes(row.locked_file), f"{file_id}|file")), until=_utc(row.yes_until).date())

    # ---------- the customer ----------
    def _join(self, c, me: dict, code: str):
        invite_id, invite_key = _from_invite(code)
        row = c.execute(sa.select(FILES).where(FILES.c.invite_id == invite_id, FILES.c.customer_id.is_(None)).with_for_update()).first()
        if row is None or _utc(row.invite_until) < _now():
            raise Problem("That code doesn't work. Ask your bank for a new one.")
        file_key = _unlock(invite_key, bytes(row.key_invite), f"{row.id}|invite")
        public = c.scalar(sa.select(ACCOUNTS.c.public).where(ACCOUNTS.c.id == me["id"]))
        done = c.execute(FILES.update().where(FILES.c.id == row.id, FILES.c.customer_id.is_(None)).values(
            customer_id=me["id"], key_customer=_seal(bytes(public), file_key, f"{row.id}|customer"), invite_id=None, invite_until=None, key_invite=None))
        if done.rowcount != 1:
            raise Problem("That code was already used.")

    def join(self, me: dict, code: str):
        """For a customer whose bank removed their file."""
        with self.db.begin() as c:
            self._check(c, me, "customer")
            if c.scalar(sa.select(FILES.c.id).where(FILES.c.customer_id == me["id"])):
                raise Problem("You already have a bank.")
            self._join(c, me, code)

    def my_file(self, me: dict) -> dict | None:
        """The customer's own file, their bank's name, whether the bank may look, and who looked."""
        with self.db.connect() as c:
            self._check(c, me, "customer")
            row = c.execute(sa.select(FILES, ACCOUNTS.c.name.label("bank")).join(ACCOUNTS, ACCOUNTS.c.id == FILES.c.bank_id)
                            .where(FILES.c.customer_id == me["id"])).first()
            if row is None:
                return None
            looks = c.execute(sa.select(LOOKS.c.time, LOOKS.c.action, LOOKS.c.allowed).where(LOOKS.c.file_id == row.id)
                              .order_by(LOOKS.c.id.desc())).all()
        file_key = _open_seal(me["private"], bytes(row.key_customer), f"{row.id}|customer")
        return dict(bank=row.bank, shared=self._shared(row), until=_utc(row.yes_until).date() if self._shared(row) else None,
                    person=json.loads(_unlock(file_key, bytes(row.locked_file), f"{row.id}|file")),
                    looks=[dict(time=_utc(x.time), action=x.action, allowed=x.allowed) for x in looks])

    def _my_row(self, c, me: dict):
        self._check(c, me, "customer")
        row = c.execute(sa.select(FILES).where(FILES.c.customer_id == me["id"]).with_for_update()).first()
        if row is None:
            raise AccessDenied("No file")
        return row, _open_seal(me["private"], bytes(row.key_customer), f"{row.id}|customer")

    def say_yes(self, me: dict):
        with self.db.begin() as c:
            row, file_key = self._my_row(c, me)
            public = c.scalar(sa.select(ACCOUNTS.c.public).where(ACCOUNTS.c.id == row.bank_id))
            c.execute(FILES.update().where(FILES.c.id == row.id).values(
                key_bank=_seal(bytes(public), file_key, f"{row.id}|bank"), yes_until=_now() + timedelta(days=DAYS)))
            self._look(c, row.id, "you said yes", True)

    def say_stop(self, me: dict):
        """Take the bank's key away and change the lock, so a copy of the old key opens nothing new."""
        with self.db.begin() as c:
            row, old = self._my_row(c, me)
            data, new = _unlock(old, bytes(row.locked_file), f"{row.id}|file"), AESGCM.generate_key(bit_length=256)
            public = c.scalar(sa.select(ACCOUNTS.c.public).where(ACCOUNTS.c.id == me["id"]))
            c.execute(FILES.update().where(FILES.c.id == row.id).values(
                locked_file=_lock(new, data, f"{row.id}|file"), key_customer=_seal(bytes(public), new, f"{row.id}|customer"),
                key_bank=None, yes_until=None))
            self._look(c, row.id, "you stopped sharing", True)

    # ---------- housekeeping ----------
    @staticmethod
    def _look(c, file_id: str, action: str, allowed: bool):
        c.execute(LOOKS.insert().values(file_id=file_id, time=_now(), action=action, allowed=allowed))
        old = sa.select(LOOKS.c.id).where(LOOKS.c.file_id == file_id).order_by(LOOKS.c.id.desc()).offset(MAX_LOOKS).limit(1)
        last = c.scalar(old)
        if last is not None:
            c.execute(LOOKS.delete().where(LOOKS.c.file_id == file_id, LOOKS.c.id <= last))

    @staticmethod
    def _delete_files(c, which):
        ids = c.scalars(sa.select(FILES.c.id).where(which)).all()
        c.execute(LOOKS.delete().where(LOOKS.c.file_id.in_(ids)))
        c.execute(FILES.delete().where(FILES.c.id.in_(ids)))

    def _delete(self, c, which):
        ids = c.scalars(sa.select(ACCOUNTS.c.id).where(which)).all()
        self._delete_files(c, sa.or_(FILES.c.bank_id.in_(ids), FILES.c.customer_id.in_(ids)))
        c.execute(ACCOUNTS.delete().where(ACCOUNTS.c.id.in_(ids)))

    def clear_old(self, now: datetime | None = None):
        """Unused accounts go after 90 days, unused invites after 7, and a yes that ended takes the bank's key with it."""
        now = now or _now()
        with self.db.begin() as c:
            self._delete(c, ACCOUNTS.c.used < now - timedelta(days=KEEP_DAYS))
            self._delete_files(c, sa.and_(FILES.c.customer_id.is_(None), FILES.c.invite_until < now))
            c.execute(FILES.update().where(FILES.c.yes_until < now).values(key_bank=None, yes_until=None))
