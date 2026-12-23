"""Web push to the user's own browsers (RFC 8030/8188/8291/8292). Off until a browser is switched on in Alerts.

The message is encrypted for that one browser, so the push service of Google/Apple/Mozilla/Microsoft cannot read it.
"""
import base64
import json
import logging
import os
import re
import struct
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import select

from .config import PUBLIC_URL, _file_secret
from .models import PushSub

log = logging.getLogger("trademind.push")
# Only real push services: a stored endpoint is a URL this server will call, so it must not point anywhere else.
HOSTS = re.compile(r"^(fcm\.googleapis\.com|([a-z0-9-]+\.)*push\.services\.mozilla\.com|([a-z0-9-]+\.)*push\.apple\.com|([a-z0-9-]+\.)*notify\.windows\.com)$")
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
unb = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
raw_pub = lambda k: k.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)  # noqa: E731


def _key():
    pem = _file_secret("push.key", lambda: ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())
    return serialization.load_pem_private_key(pem.encode(), None)


def public_key() -> str:
    return b64(raw_pub(_key().public_key()))


def valid(endpoint: str, p256dh: str, auth: str) -> bool:
    u = urlsplit(endpoint)
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb(p256dh))
        return u.scheme == "https" and not u.port and not u.username and bool(HOSTS.match(u.hostname or "")) and len(unb(auth)) == 16 and len(endpoint) <= 1000
    except ValueError:
        return False


def _hkdf(salt, ikm, info, n):
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=salt, info=info).derive(ikm)


def encrypt(data: bytes, p256dh: str, auth: str, _eph=None, _salt=None) -> bytes:
    ua = unb(p256dh)
    eph, salt = _eph or ec.generate_private_key(ec.SECP256R1()), _salt or os.urandom(16)
    me = raw_pub(eph.public_key())
    secret = eph.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua))
    ikm = _hkdf(unb(auth), secret, b"WebPush: info\0" + ua + me, 32)
    cek, nonce = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\0", 16), _hkdf(salt, ikm, b"Content-Encoding: nonce\0", 12)
    return salt + struct.pack("!IB", 4096, len(me)) + me + AESGCM(cek).encrypt(nonce, data + b"\2", None)


def vapid(endpoint: str) -> str:
    k, u = _key(), urlsplit(endpoint)
    sub = os.getenv("TM_PUSH_CONTACT") or (PUBLIC_URL if PUBLIC_URL.startswith("https://") else "mailto:owner@example.com")
    head = b64(b'{"typ":"JWT","alg":"ES256"}') + "." + b64(json.dumps(dict(aud=f"{u.scheme}://{u.netloc}", exp=int(time.time()) + 12 * 3600, sub=sub)).encode())
    r, s = decode_dss_signature(k.sign(head.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={public_key()}"


def send(db, user_id: int, title: str, body: str, link="/alerts") -> str | None:
    subs = list(db.scalars(select(PushSub).where(PushSub.user_id == user_id)))
    if not subs:
        return None
    msg = json.dumps(dict(title=title[:120], body=(body or "")[:600], link=link or "/alerts"), ensure_ascii=False).encode()[:3000]
    ok, bad = 0, []
    for s in subs:
        try:
            r = httpx.post(s.endpoint, content=encrypt(msg, s.p256dh, s.auth), headers={"Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "43200", "Urgency": "high", "Authorization": vapid(s.endpoint)}, timeout=12)
            if r.status_code in (404, 410):        # the browser unsubscribed
                db.delete(s)
                bad.append("device hata diya gaya")
            elif r.status_code >= 300:
                bad.append(f"HTTP {r.status_code}")
            else:
                ok += 1
        except Exception as e:  # noqa: BLE001 - delivery must not break the alert run; the endpoint is not logged
            bad.append(type(e).__name__)
    db.commit()
    if bad:
        log.warning("push: %s", ", ".join(bad))
    return (f"sent to {ok}" if ok else "failed") + (f" ({', '.join(bad)})" if bad else "")
