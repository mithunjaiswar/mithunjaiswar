"""Encrypted export/restore of one space. Broker secrets are never included."""
import base64
import gzip
import hashlib
import json
import secrets
from datetime import date, datetime
from decimal import Decimal

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from .models import SCOPED, PaperAccount, PaperEquity, PaperOrder, PaperPosition

MAGIC = b"TMB1"
CHILD = [PaperOrder, PaperPosition, PaperEquity]


def _key(pw, salt):
    return Fernet(base64.urlsafe_b64encode(hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 2**20, dklen=32)))


def _ser(v):
    return {"$d": str(v)} if isinstance(v, Decimal) else {"$t": v.isoformat()} if isinstance(v, datetime) else {"$a": v.isoformat()} if isinstance(v, date) else v


def _de(v):
    if isinstance(v, dict) and len(v) == 1:
        k, x = next(iter(v.items()))
        f = {"$d": Decimal, "$t": datetime.fromisoformat, "$a": date.fromisoformat}.get(k)
        return f(x) if f else v
    return v


def _row(o):
    return {c.key: _ser(getattr(o, c.key)) for c in o.__table__.columns if c.key not in ("user_id", "space")}


def dump(ctx, pw) -> bytes:
    d = {m.__tablename__: [_row(o) for o in ctx.all(m)] for m in [*SCOPED, PaperAccount]}
    ids = [a.id for a in ctx.all(PaperAccount)]
    for m in CHILD:
        d[m.__tablename__] = [_row(o) for o in ctx.db.scalars(select(m).where(m.account_id.in_(ids)))]
    salt = secrets.token_bytes(16)
    return MAGIC + salt + _key(pw, salt).encrypt(gzip.compress(json.dumps(d).encode()))


def load(ctx, raw: bytes, pw: str) -> int:
    if raw[:4] != MAGIC:
        raise ValueError("Ye TradeMind backup file nahi hai")
    try:
        d = json.loads(gzip.decompress(_key(pw, raw[4:20]).decrypt(raw[20:])))
    except InvalidToken as e:
        raise ValueError("Passphrase galat hai ya file kharab hai") from e
    db, n, tids, aids = ctx.db, 0, {}, {}
    try:
        for m in [*SCOPED, PaperAccount]:
            ctx.wipe(m)
        for m in [*SCOPED, PaperAccount]:
            made = []
            for x in d.get(m.__tablename__, []):
                old = x.pop("id")
                x = {k: _de(v) for k, v in x.items()}
                if x.get("trade_id"):
                    x["trade_id"] = tids.get(x["trade_id"])
                o = m(user_id=ctx.user.id, space=ctx.space, **x)
                db.add(o)
                made.append((old, o))
            db.flush()
            if m.__tablename__ == "trades":
                tids = {a: o.id for a, o in made}
            if m is PaperAccount:
                aids = {a: o.id for a, o in made}
            n += len(made)
        for m in CHILD:
            for x in d.get(m.__tablename__, []):
                x.pop("id", None)
                x = {k: _de(v) for k, v in x.items()}
                x["account_id"] = aids[x["account_id"]]
                db.add(m(**x))
                n += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    return n
