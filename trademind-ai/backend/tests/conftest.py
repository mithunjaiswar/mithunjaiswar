"""Every run uses a throw-away database filled with synthetic prices. TM_TEST_DATABASE_URL switches it to PostgreSQL."""
import os
import tempfile

T = tempfile.mkdtemp(prefix="tm-test-")
os.environ.update(TM_DATA_DIR=T, TM_SCHEDULER="0", TM_SETUP_CODE="TESTCODE", TM_COOKIE_SECURE="0", TM_CACHE_DIR=T + "/cache")
os.environ["TM_DATABASE_URL"] = os.getenv("TM_TEST_DATABASE_URL") or f"sqlite:///{T}/test.db"
for k in ("ANTHROPIC_API_KEY", "SMTP_HOST", "TELEGRAM_BOT_TOKEN"):
    os.environ.pop(k, None)

from datetime import date, datetime, timedelta  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbm  # noqa: E402
from app import models as M  # noqa: E402
from app.main import app  # noqa: E402
from app.market import calendar as cal  # noqa: E402
from app.market import store  # noqa: E402

SYMS = ["AAA", "BBB", "CCC", "DDD", "SPLT"]
PW = "correct-horse-9"


@pytest.fixture(autouse=True, scope="session")
def no_network():
    """A test must never reach the internet; the ones that need a reply patch httpx themselves."""
    import httpx

    def deny(*a, **k):
        raise httpx.ConnectError("network blocked in tests")
    mp = pytest.MonkeyPatch()
    mp.setattr(httpx, "get", deny)
    mp.setattr(httpx, "post", deny)
    yield
    mp.undo()


def last_session() -> date:
    d = cal.now_ist().date() - timedelta(days=1)
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d


@pytest.fixture(scope="session")
def market():
    dbm.Base.metadata.drop_all(dbm.engine)
    dbm.init_db()
    end, days = last_session(), []
    d = end
    while len(days) < 700:
        if cal.is_trading_day(d):
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()
    rng = np.random.default_rng(5)
    split_at = days[-200]
    with dbm.SessionLocal() as s:
        for n, sym in enumerate(SYMS):
            s.add(M.Instrument(symbol=sym, name=f"{sym} Industries Limited", isin=f"INE{n:03d}A01010", industry=["Healthcare", "Construction"][n % 2], nifty500=True, mcap=1e11 * (n + 1)))
            c = 100 * (n + 1) * np.exp(np.cumsum(rng.normal(.0006, .015, len(days))))
            if sym == "SPLT":
                c[-200:] /= 5
            pc = None
            for i, day in enumerate(days):
                o = c[i] * (1 + rng.normal(0, .003))
                hi, lo = max(o, c[i]) * 1.006, min(o, c[i]) * .994
                s.add(M.Price(symbol=sym, date=day, open=round(o, 2), high=round(hi, 2), low=round(lo, 2), close=round(c[i], 2), prev_close=pc, volume=2_000_000, turnover=2e6 * c[i], trades=1000, deliv_pct=45.0))
                pc = round(c[i], 2)
        s.add(M.CorpAction(symbol="SPLT", ex_date=split_at, purpose="FVSPLT FRM RS 10 TO RS 2", kind="split", factor=.2))
        s.add(M.CorpAction(symbol="AAA", ex_date=days[-50], purpose="DIV - RS 5 PER SH", kind="dividend", amount=5.0))
        s.add(M.CorpAction(symbol="AAA", ex_date=days[-50], purpose="AGM/DIV - RS 5 PER SH", kind="dividend", amount=5.0))
        nf = 20000 * np.exp(np.cumsum(rng.normal(.0004, .009, len(days))))
        for i, day in enumerate(days):
            s.add(M.IndexPrice(name="NIFTY 50", date=day, open=nf[i], high=nf[i] * 1.004, low=nf[i] * .996, close=nf[i]))
            s.add(M.IndexPrice(name="INDIA VIX", date=day, open=14, high=15, low=13, close=14))
        s.commit()
    store.clear_cache()
    return dict(days=days, split=split_at)


@pytest.fixture
def db(market):
    with dbm.SessionLocal() as s:
        yield s


class Api:
    def __init__(self, space="real"):
        self.c = TestClient(app, headers={"x-requested-with": "TradeMind", "x-space": space})

    def __call__(self, method, path, code=200, **kw):
        r = self.c.request(method, "/api" + path, **kw)
        assert r.status_code == code, f"{method} {path}: {r.status_code} {r.text[:300]}"
        return r.json() if "json" in r.headers.get("content-type", "") else r

    def get(self, p, **k): return self("GET", p, **k)
    def post(self, p, body=None, **k): return self("POST", p, **({"json": body if body is not None else {}} | k))
    def put(self, p, body, **k): return self("PUT", p, json=body, **k)
    def rm(self, p, **k): return self("DELETE", p, **k)


@pytest.fixture(scope="session")
def api(market):
    a = Api()
    if a.get("/auth/state")["setup"]:
        a.post("/auth/setup", dict(email="owner@example.com", name="Owner", password=PW, code="WRONG"), code=403)
        a.post("/auth/setup", dict(email="owner@example.com", name="Owner", password=PW, code="TESTCODE"))
    else:
        a.post("/auth/login", dict(email="owner@example.com", password=PW))
    return a


@pytest.fixture
def clean(api):
    """An empty real space."""
    api.post("/wipe", {"confirm": "DELETE"})
    yield api
    api.post("/wipe", {"confirm": "DELETE"})


__all__ = ["datetime", "pd"]
