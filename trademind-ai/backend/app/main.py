"""TradeMind AI: one process serves the API, the websocket and the built web app."""
import asyncio
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config, jobs
from .db import SessionLocal, init_db
from .market import live
from .models import User
from .routes import auth, market, me, more, trade
from .security import COOKIE, session_user

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)      # request URLs can carry tokens
logging.getLogger("apscheduler").setLevel(logging.WARNING)


@asynccontextmanager
async def life(_):
    init_db()
    config.secret_key()
    with SessionLocal() as db:
        first = db.query(User).count() == 0
    if first:
        print(f"\n  TradeMind AI setup code: {config.setup_code()}   (account banate waqt chahiye, agar browser isi computer par nahi hai)\n", flush=True)
    if config.SCHEDULER:
        jobs.start()
    yield
    if jobs.sched.running:
        jobs.sched.shutdown(wait=False)


app = FastAPI(title="TradeMind AI", lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=2000)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)
CSP = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self' ws: wss:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


@app.middleware("http")
async def guard(req: Request, nxt):
    api = req.url.path.startswith("/api/")
    if api and req.method not in ("GET", "HEAD", "OPTIONS") and req.headers.get("x-requested-with") != "TradeMind":
        res = JSONResponse({"detail": "Missing request header"}, 403)       # a foreign site cannot add this header without CORS
    elif int(req.headers.get("content-length") or 0) > 25 * 2**20:
        res = JSONResponse({"detail": "File 25 MB se badi hai"}, 413)
    else:
        res = await nxt(req)
    h = res.headers
    h["X-Content-Type-Options"], h["X-Frame-Options"], h["Referrer-Policy"] = "nosniff", "DENY", "same-origin"
    h["Content-Security-Policy"] = CSP
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    if config.COOKIE_SECURE:
        h["Strict-Transport-Security"] = "max-age=31536000"
    if api:
        h["Cache-Control"] = "no-store"
    return res


for m in (auth, market, more, me, trade):
    app.include_router(m.r)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.websocket("/ws")
async def ws(s: WebSocket):
    """Pushes feed status and quotes for the symbols the page asks for."""
    o = s.headers.get("origin")
    if o and urlsplit(o).netloc != s.headers.get("host"):
        return await s.close(4403)

    def user():
        with SessionLocal() as db:
            f = session_user(db, s.cookies.get(COOKIE))
            return f[0].id if f else None
    uid = await asyncio.to_thread(user)
    if not uid:
        return await s.close(4401)
    await s.accept()
    want: list[str] = []

    def snap():
        with SessionLocal() as db:
            return dict(type="tick", feed=live.feed_status(db, uid), quotes=live.quotes(db, want, uid) if want else {}, jobs={k: v for k, v in jobs.progress.items()})
    try:
        while True:
            t = await asyncio.to_thread(snap)
            await s.send_json(t)
            try:
                m = await asyncio.wait_for(s.receive_json(), 15 if t["feed"]["kind"] != "eod" or t["jobs"] else 60)
                want = [str(x)[:40] for x in m.get("symbols", [])][:100] if isinstance(m, dict) else want
            except (asyncio.TimeoutError, ValueError):
                if not await asyncio.to_thread(user):
                    return await s.close(4401)
    except (WebSocketDisconnect, RuntimeError):
        pass


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
def no_api(path: str):
    return JSONResponse({"detail": "Not found"}, 404)


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    root = config.FRONTEND_DIST.resolve()
    f = (root / path).resolve()
    if path and f.is_relative_to(root) and f.is_file():
        return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"})
    if (root / "index.html").is_file():
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Frontend build nahi mila. frontend folder mein: npm ci && npm run build"}, 503)
