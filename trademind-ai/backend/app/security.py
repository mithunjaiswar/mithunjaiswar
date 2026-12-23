"""Password hashing, sessions, TOTP, encryption at rest, login throttling, audit."""
import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from collections import defaultdict, deque
from datetime import timedelta

from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select

from .config import IDLE_MINUTES, secret_key
from .db import get_db, utcnow
from .models import Audit, Session, User

COOKIE = "tm_session"
MAX_SESSION_DAYS = 14
_attempts: dict[str, deque] = defaultdict(deque)


def fernet() -> Fernet:
    # Derived so that any strong string can be used as TM_SECRET_KEY.
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret_key().encode()).digest()))


def encrypt(data) -> str:
    return fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt(token: str):
    return json.loads(fernet().decrypt(token.encode()))


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 2**20)
    return f"scrypt${salt.hex()}${dk.hex()}"


def check_password(pw: str, stored: str) -> bool:
    _, salt, dk = stored.split("$")
    got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64 * 2**20)
    return hmac.compare_digest(got.hex(), dk)


_DUMMY = hash_password("no-such-user")


def totp_at(secret: str, counter: int) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", counter), "sha1").digest()
    o = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[o:o + 4])[0] & 0x7FFFFFFF) % 10**6:06d}"


def verify_totp(secret: str, code: str, last: int = 0) -> int:
    """Return the matching time counter, or 0. A counter at or before `last` is refused (replay)."""
    now = int(time.time() // 30)
    for c in (now, now - 1, now + 1):
        if c > last and hmac.compare_digest(totp_at(secret, c), (code or "").strip()):
            return c
    return 0


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def throttle(key: str, limit=6, window=900):
    q, now = _attempts[key], time.time()
    while q and q[0] < now - window:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Bahut zyada koshish ho gayi. 15 minute baad try karein.")
    q.append(now)


def clear_throttle(key: str):
    _attempts.pop(key, None)


def audit(db, action: str, detail: str = "", user_id=None, ip=""):
    db.add(Audit(action=action, detail=detail[:400], user_id=user_id, ip=ip))
    db.commit()


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(db, user: User, request: Request) -> str:
    token = secrets.token_urlsafe(32)
    db.add(Session(token_hash=_h(token), id=secrets.token_hex(8), user_id=user.id,
                   device=request.headers.get("user-agent", "")[:300], ip=client_ip(request)))
    db.commit()
    return token


def session_user(db, token: str | None) -> tuple[User, Session] | None:
    if not token:
        return None
    s = db.get(Session, _h(token))
    if not s:
        return None
    now = utcnow()
    if s.last_seen < now - timedelta(minutes=IDLE_MINUTES) or s.created_at < now - timedelta(days=MAX_SESSION_DAYS):
        db.delete(s)
        db.commit()
        return None
    if s.last_seen < now - timedelta(seconds=30):
        s.last_seen = now
        db.commit()
    return db.get(User, s.user_id), s


class Ctx:
    """The caller's identity plus the data space (real or demo) every query must be filtered by."""

    def __init__(self, db, user, session, space):
        self.db, self.user, self.session, self.space = db, user, session, space

    def q(self, model):
        return select(model).where(model.user_id == self.user.id, model.space == self.space)

    def all(self, model, *order):
        return list(self.db.scalars(self.q(model).order_by(*order) if order else self.q(model)))

    def one(self, model, id_: int):
        row = self.db.scalar(self.q(model).where(model.id == id_))
        if not row:
            raise HTTPException(404, "Record nahi mila")
        return row

    def add(self, model, **kw):
        row = model(user_id=self.user.id, space=self.space, **kw)
        self.db.add(row)
        self.db.commit()
        return row

    def wipe(self, model):
        self.db.execute(delete(model).where(model.user_id == self.user.id, model.space == self.space))

    def setting(self, key, default=None):
        from .models import Setting
        row = self.db.scalar(self.q(Setting).where(Setting.key == key))
        return row.value if row else ({} if default is None else default)

    def set_setting(self, key, value):
        from .models import Setting
        row = self.db.scalar(self.q(Setting).where(Setting.key == key))
        if row:
            row.value = value
            self.db.commit()
        else:
            self.add(Setting, key=key, value=value)


def current(request: Request, db=Depends(get_db)) -> Ctx:
    found = session_user(db, request.cookies.get(COOKIE))
    if not found:
        raise HTTPException(401, "Login required")
    space = request.headers.get("x-space") or request.query_params.get("space") or "real"
    if space not in ("real", "demo"):
        raise HTTPException(400, "Invalid space")
    return Ctx(db, *found, space)
