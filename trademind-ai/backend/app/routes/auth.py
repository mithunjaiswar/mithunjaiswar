import base64
import hmac
import io
import re
import secrets

import segno
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from .. import config
from ..db import get_db
from ..models import Audit, Session, User
from ..security import COOKIE, _DUMMY, Ctx, audit, check_password, clear_throttle, client_ip, current, decrypt, encrypt, hash_password, new_session, session_user, throttle, verify_totp

r = APIRouter(prefix="/api/auth")


class Setup(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(max_length=200)
    password: str = Field(min_length=10, max_length=200)
    code: str = ""


class Login(BaseModel):
    email: str
    password: str = Field(max_length=200)
    otp: str = ""


class Code(BaseModel):
    code: str


class Pw(BaseModel):
    old: str
    new: str = Field(min_length=10, max_length=200)


def set_cookie(resp, token):
    resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=config.COOKIE_SECURE, max_age=14 * 86400, path="/")


def is_local(req: Request) -> bool:
    return client_ip(req) in ("127.0.0.1", "::1") and "x-forwarded-for" not in req.headers


@r.get("/state")
def state(request: Request, db=Depends(get_db)):
    found = session_user(db, request.cookies.get(COOKIE))
    u = found[0] if found else None
    setup = db.scalar(select(func.count(User.id))) == 0
    return dict(setup=setup, need_code=setup and not is_local(request), user=u and dict(name=u.name, email=u.email, mfa=u.totp_enabled), idle_minutes=config.IDLE_MINUTES)


@r.post("/setup")
def setup(b: Setup, request: Request, resp: Response, db=Depends(get_db)):
    throttle(f"setup:{client_ip(request)}")
    if db.scalar(select(func.count(User.id))):
        raise HTTPException(403, "Account pehle se bana hua hai")
    if not is_local(request) and not hmac.compare_digest(b.code.strip().upper(), config.setup_code()):
        raise HTTPException(403, "Setup code galat hai. Ye server ke terminal/log mein dikhta hai.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", b.email):
        raise HTTPException(422, "Email sahi nahi hai")
    u = User(email=b.email.lower(), name=b.name, password=hash_password(b.password))
    db.add(u)
    db.commit()
    set_cookie(resp, new_session(db, u, request))
    audit(db, "setup", "Owner account created", u.id, client_ip(request))
    return dict(ok=True)


@r.post("/login")
def login(b: Login, request: Request, resp: Response, db=Depends(get_db)):
    ip = client_ip(request)
    keys = [f"login:{ip}", f"login:{b.email.lower()}"]
    for k in keys:
        throttle(k, 8)
    u = db.scalar(select(User).where(User.email == b.email.lower()))
    good = check_password(b.password, u.password if u else _DUMMY) and u is not None
    if not good:
        audit(db, "login_failed", "", u.id if u else None, ip)
        raise HTTPException(401, "Email ya password galat hai")
    if u.totp_enabled:
        if not b.otp:
            return dict(ok=False, otp_required=True)
        c = verify_totp(decrypt(u.totp_secret), b.otp, u.totp_last)
        if not c:
            audit(db, "otp_failed", "", u.id, ip)
            raise HTTPException(401, "Authenticator code galat hai")
        u.totp_last = c
        db.commit()
    for k in keys:
        clear_throttle(k)
    set_cookie(resp, new_session(db, u, request))
    audit(db, "login", request.headers.get("user-agent", "")[:200], u.id, ip)
    return dict(ok=True)


@r.post("/logout")
def logout(resp: Response, c: Ctx = Depends(current)):
    c.db.delete(c.session)
    audit(c.db, "logout", "", c.user.id)
    resp.delete_cookie(COOKIE, path="/")
    return dict(ok=True)


@r.post("/mfa/start")
def mfa_start(c: Ctx = Depends(current)):
    if c.user.totp_enabled:
        raise HTTPException(400, "MFA pehle se on hai")
    s = base64.b32encode(secrets.token_bytes(20)).decode()
    c.user.totp_secret = encrypt(s)
    c.db.commit()
    buf = io.BytesIO()
    segno.make(f"otpauth://totp/TradeMind:{c.user.email}?secret={s}&issuer=TradeMind").save(buf, kind="svg", scale=5, border=2, dark="#000", light="#fff")
    return dict(secret=s, qr="data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode())


@r.post("/mfa/enable")
def mfa_enable(b: Code, c: Ctx = Depends(current)):
    throttle(f"mfa:{c.user.id}", 10)
    k = c.user.totp_secret and verify_totp(decrypt(c.user.totp_secret), b.code)
    if not k:
        raise HTTPException(400, "Code match nahi hua")
    c.user.totp_enabled, c.user.totp_last = True, k
    c.db.commit()
    audit(c.db, "mfa_on", "", c.user.id)
    return dict(ok=True)


@r.post("/mfa/disable")
def mfa_disable(b: Code, c: Ctx = Depends(current)):
    throttle(f"mfa:{c.user.id}", 10)
    if not c.user.totp_enabled or not verify_totp(decrypt(c.user.totp_secret), b.code, c.user.totp_last):
        raise HTTPException(400, "Code match nahi hua")
    c.user.totp_enabled, c.user.totp_secret = False, None
    c.db.commit()
    audit(c.db, "mfa_off", "", c.user.id)
    return dict(ok=True)


@r.post("/password")
def password(b: Pw, c: Ctx = Depends(current)):
    throttle(f"pw:{c.user.id}")
    if not check_password(b.old, c.user.password):
        raise HTTPException(400, "Purana password galat hai")
    c.user.password = hash_password(b.new)
    c.db.execute(delete(Session).where(Session.user_id == c.user.id, Session.id != c.session.id))
    audit(c.db, "password_changed", "Other devices logged out", c.user.id)
    return dict(ok=True)


@r.get("/devices")
def devices(c: Ctx = Depends(current)):
    ss = c.db.scalars(select(Session).where(Session.user_id == c.user.id).order_by(Session.last_seen.desc()))
    lg = c.db.scalars(select(Audit).where(Audit.user_id == c.user.id).order_by(Audit.id.desc()).limit(60))
    return dict(devices=[dict(id=s.id, device=s.device, ip=s.ip, created=s.created_at, seen=s.last_seen, current=s.id == c.session.id) for s in ss], audit=[dict(at=a.at, action=a.action, detail=a.detail, ip=a.ip) for a in lg])


@r.delete("/devices/{sid}")
def revoke(sid: str, c: Ctx = Depends(current)):
    c.db.execute(delete(Session).where(Session.user_id == c.user.id, Session.id == sid))
    audit(c.db, "device_removed", sid, c.user.id)
    return dict(ok=True)
