"""End-to-end API flows on the synthetic market: auth, spaces, imports, portfolio, paper, backup, brokers."""
import io
import time

import pandas as pd
import pytest
from conftest import PW, Api

from app import brokers, security
from app import models as M
from app.main import app
from app.market import store


def up(api, kind, text, commit=True, name="t.csv", code=200):
    raw = text if isinstance(text, bytes) else text.encode()
    return api("POST", f"/import/{kind}", code, files={"file": (name, raw)}, data={"commit": str(commit).lower()})


def tradebook(days):
    d = [str(days[i]) for i in (-300, -290, -100, -90)]
    return ("Client,ABC\n\nsymbol,isin,trade_date,exchange,segment,series,trade_type,auction,quantity,price,trade_id,order_id,order_execution_time\n"
            f"AAA,INE000A01010,{d[0]},NSE,EQ,EQ,buy,false,100,100.5,T1,O1,{d[0]}T10:00:00\n"
            f"SPLT,INE004A01010,{d[1]},NSE,EQ,EQ,buy,false,10,500,T2,O2,{d[1]}T10:05:00\n"
            f"AAA,INE000A01010,{d[2]},NSE,EQ,EQ,sell,false,40,120,T3,O3,{d[2]}T11:00:00\n"
            f"NIFTY26DECFUT,,{d[3]},NSE,FO,,buy,false,50,20000,T4,O4,{d[3]}T11:00:00\n")


# ---------- auth ----------
def test_every_api_route_needs_login(api):
    anon = Api()
    open_ = {"/api/auth/state", "/api/auth/setup", "/api/auth/login", "/api/auth/logout", "/api/brokers/callback", "/api/ping", "/api/healthz"}
    seen = 0

    def walk(rs):
        for r in rs:
            if hasattr(r, "original_router"):
                yield from walk(r.original_router.routes)
            elif hasattr(r, "routes"):
                yield from walk(r.routes)
            else:
                yield r
    for r in walk(app.routes):
        p = getattr(r, "path", "")
        if not p.startswith("/api") or p in open_ or "{path" in p or not getattr(r, "methods", None):
            continue
        for m in r.methods - {"HEAD", "OPTIONS"}:
            q = p.replace("{", "").replace("}", "")
            s = anon.c.request(m, q, json={} if m != "GET" else None).status_code
            assert s == 401, (m, p, s)
            seen += 1
    assert seen > 90


def test_csrf_header_and_security_headers(api):
    r = api.c.post("/api/watchlist", json={"symbol": "AAA"}, headers={"x-requested-with": ""})
    assert r.status_code == 403
    h = api.c.get("/api/auth/state").headers
    assert "default-src 'self'" in h["content-security-policy"] and h["x-frame-options"] == "DENY" and h["cache-control"] == "no-store"


def test_wrong_password_and_throttle(api):
    security._attempts.clear()
    a = Api()
    for _ in range(8):
        a.post("/auth/login", dict(email="owner@example.com", password="wrong-password"), code=401)
    a.post("/auth/login", dict(email="owner@example.com", password=PW), code=429)
    security._attempts.clear()


def test_second_account_refused(api):
    Api().post("/auth/setup", dict(email="x@example.com", name="X", password=PW, code="TESTCODE"), code=403)
    security._attempts.clear()


def test_mfa_flow_and_replay(api, monkeypatch):
    s = api.post("/auth/mfa/start")
    now = time.time()
    code = security.totp_at(s["secret"], int(now // 30))
    assert api.c.post("/api/auth/mfa/enable", json={"code": "12"}).status_code in (400, 401, 422)
    api.post("/auth/mfa/enable", {"code": code})
    b = Api()
    assert b.post("/auth/login", dict(email="owner@example.com", password=PW)) == dict(ok=False, otp_required=True)
    b.post("/auth/login", dict(email="owner@example.com", password=PW, otp=code), code=401)             # same code cannot be used twice
    monkeypatch.setattr(time, "time", lambda: now + 60)
    n1 = security.totp_at(s["secret"], int((now + 60) // 30))
    assert b.post("/auth/login", dict(email="owner@example.com", password=PW, otp=n1))["ok"]
    monkeypatch.setattr(time, "time", lambda: now + 120)
    api.post("/auth/mfa/disable", {"code": security.totp_at(s["secret"], int((now + 120) // 30))})
    security._attempts.clear()


def test_logout_and_device_removal(api):
    b = Api()
    b.post("/auth/login", dict(email="owner@example.com", password=PW))
    mine = next(d["id"] for d in b.get("/auth/devices")["devices"] if d["current"])
    api.rm(f"/auth/devices/{mine}")
    b.get("/portfolio", code=401)
    b.post("/auth/login", dict(email="owner@example.com", password=PW))
    b.post("/auth/logout")
    b.get("/portfolio", code=401)


def test_rfc6238_vector():
    import base64
    s = base64.b32encode(b"12345678901234567890").decode()
    assert security.totp_at(s, 59 // 30)[-6:] == "287082"


# ---------- import ----------
def test_tradebook_import_split_and_no_duplicates(clean, market):
    f = tradebook(market["days"])
    p = up(clean, "tradebook", f, commit=False)
    assert (p["parsed"], p["new"], p["error_count"], p["committed"]) == (3, 3, 1, False)
    assert clean.get("/trades")["total"] == 0
    assert up(clean, "tradebook", f)["new"] == 3
    again = up(clean, "tradebook", f)
    assert again["new"] == 0 and again["existing"] == 3 and clean.get("/trades")["total"] == 3
    d = clean.get("/portfolio")
    h = {x["symbol"]: x for x in d["holdings"]}
    assert h["AAA"]["qty"] == 60 and h["SPLT"]["qty"] == 50                 # 10 shares became 50 on the split
    assert float(h["SPLT"]["invested"] if "invested" in h["SPLT"] else h["SPLT"]["cost"]) == pytest.approx(5000)
    assert d["totals"]["realised"] == pytest.approx(40 * 19.5)
    assert clean.get("/dividends")["rows"][0]["amount"] == 300              # 60 x Rs 5, repeated announcement counted once
    assert d["totals"]["charges_estimated"] > 0


def test_excel_and_other_broker_headers(clean, market):
    d = market["days"][-60]
    b = io.BytesIO()
    pd.DataFrame([["Name", "X", None, None, None, None], ["Scrip Name", "Buy/Sell", "Qty", "Price", "Trade Date", "Total Charges"], ["BBB-EQ", "B", 5, "1,200.50", d.strftime("%d-%m-%Y"), 3.25]]).to_excel(b, header=False, index=False)
    assert up(clean, "tradebook", b.getvalue(), name="x.xlsx")["new"] == 1
    t = clean.get("/trades")["rows"][0]
    assert (t["symbol"], t["price"], t["charges"], t["date"]) == ("BBB", 1200.5, 3.25, str(d))


def test_bad_files(clean):
    up(clean, "tradebook", "a,b\n1,2\n", code=422)
    up(clean, "tradebook", b"%PDF-1.4", name="x.pdf", code=422)
    up(clean, "tradebook", b"PK\x03\x04junk", name="x.xlsx", code=422)


def test_identical_rows_without_ids_are_kept(clean, market):
    d = market["days"][-30]
    f = f"symbol,trade type,quantity,price,trade date\nAAA,buy,1,100,{d}\nAAA,buy,1,100,{d}\n"
    assert up(clean, "tradebook", f)["new"] == 2 and up(clean, "tradebook", f)["new"] == 0


def test_holdings_reconciliation(clean, market):
    up(clean, "tradebook", tradebook(market["days"]))
    up(clean, "holdings", "Symbol,ISIN,Quantity Available,Average Price\nAAA,INE000A01010,55,100.5\nSPLT,INE004A01010,50,100\n")
    r = str(clean.get("/portfolio")["reconciliation"])
    assert "AAA" in r


def test_bank_import_and_finance(clean):
    f = "Date,Narration,Withdrawal Amt.,Deposit Amt.\n01/10/2026,SALARY ACME,,90000\n03/10/2026,RENT PAID,20000,\n05/10/2026,SWIGGY ORDER,500.50,\n"
    assert up(clean, "bank", f)["new"] == 3 and up(clean, "bank", f)["new"] == 0
    d = clean.get("/finance")
    m = next(x for x in d["months"] if x["month"] == "2026-10")
    assert m["income"] == 90000 and m["expense"] == pytest.approx(20500.5)


# ---------- isolation, validation ----------
def test_demo_and_real_never_mix(clean):
    demo = Api("demo")
    demo.c.cookies = clean.c.cookies
    demo.post("/finance/items", dict(kind="asset", category="Gold", name="Demo gold", amount=999))
    assert not clean.get("/finance")["items"] and clean.get("/finance")["net_worth"] is None      # missing is null, never zero
    i = demo.get("/finance")["items"][0]["id"]
    clean.rm(f"/finance/items/{i}", code=404)
    demo.put("/brokers/zerodha", dict(api_key="a", api_secret="b"), code=409)
    demo.post("/wipe", {"confirm": "DELETE"})


def test_empty_account_shows_no_invented_numbers(clean):
    d = clean.get("/portfolio")
    assert d["source"] == "none" and all(v in (None, 0, False) for v in d.get("totals", {}).values())
    assert clean.get("/risk")["empty"]


@pytest.mark.parametrize("b", [dict(side="BUY", qty=-1, price=10), dict(side="BUY", qty=1, price=0), dict(side="HOLD", qty=1, price=10), dict(side="BUY", qty="NaN", price=10), dict(side="BUY", qty=1, price="Infinity")])
def test_trade_validation(clean, b):
    clean.post("/trades", dict(symbol="AAA", exchange="NSE", date="2026-01-05") | b, code=422)


def test_future_trade_refused(clean):
    clean.post("/trades", dict(symbol="AAA", exchange="NSE", date="2099-01-05", side="BUY", qty=1, price=1), code=422)


# ---------- market ----------
def test_prices_are_labelled_end_of_day(clean):
    q = clean.get("/quotes?symbols=AAA")
    q = q.get("quotes", q)
    x = q["AAA"] if isinstance(q, dict) else q[0]
    assert x["kind"] == "eod" and "NSE" in x["source"]
    clean.get("/candles/AAA?tf=5m", code=409)


def test_split_adjusted_history(db, market):
    h = store.history(db, "SPLT")
    assert abs(h.close.pct_change()).max() < .2
    assert store.raw_history(db, "SPLT").close.pct_change().min() < -.7


# ---------- paper ----------
def test_paper_order_lifecycle(clean):
    a = clean.post("/paper", dict(name="T", capital=100000, strategy=None, controls={}, replay_from=None))["id"]
    clean.post(f"/paper/{a}/orders", dict(symbol="AAA", side="BUY", kind="MARKET", qty=10, reason="test"))
    o = clean.get(f"/paper/{a}")["orders"][0]
    assert o["status"] == "pending" and o["fill_price"] is None                # never filled on a price that is already known
    assert clean.c.post(f"/api/paper/{a}/orders", json=dict(symbol="NOPE", side="BUY", qty=1)).status_code in (404, 422)
    clean.rm(f"/paper/{a}")


def test_paper_engine_rules(db, market):
    from datetime import date
    from decimal import Decimal as D

    from app.engines.paper import Engine
    ds = market["days"]
    u = db.scalar(M.User.__table__.select().with_only_columns(M.User.id))
    if u is None:
        pytest.skip("no user yet")
    a = M.PaperAccount(user_id=u, space="demo", name="eng", capital=D(100000), cash=D(100000), strategy=None, controls=dict(max_position_pct=20), started=ds[-60], state={}, active=True)
    db.add(a)
    db.flush()
    add = lambda **k: db.add(M.PaperOrder(account_id=a.id, kind=k.pop("kind", "MARKET"), status="pending", reason="", **k)) or db.flush()  # noqa: E731
    e = Engine(db, a)
    add(symbol="AAA", side="BUY", qty=10_000, placed=ds[-60])
    add(symbol="BBB", side="SELL", qty=5, placed=ds[-60])
    e.step(ds[-59])
    p = e.positions()["AAA"]
    bar = store.raw_history(db, "AAA").loc[pd.Timestamp(ds[-59])]
    assert float(p.avg) >= bar.open and float(p.qty * p.avg) <= 20_100 and a.cash >= 0          # next open plus slippage, capped size, no leverage
    st = {o.symbol: o for o in db.query(M.PaperOrder).filter_by(account_id=a.id)}
    assert st["BBB"].status == "rejected" and "position nahi" in st["BBB"].reject
    # averaging down is refused
    p.avg = p.avg * 3
    p.stop = None
    add(symbol="AAA", side="BUY", qty=1, placed=ds[-59])
    e.step(ds[-58])
    assert any("Averaging down" in (o.reject or "") for o in db.query(M.PaperOrder).filter_by(account_id=a.id))
    # cash + positions = equity, and money only moves through recorded fills
    fills = db.query(M.PaperOrder).filter_by(account_id=a.id, status="filled").all()
    flow = sum((-(o.fill_price * o.qty) if o.side == "BUY" else o.fill_price * o.qty) - o.charges for o in fills)
    assert abs(a.cash - (D(100000) + flow)) < D("0.05")
    e.c["emergency_stop"] = True
    assert e.blocked(date(2026, 1, 1), {})
    db.rollback()


def test_backtest_api(clean, market):
    ds = market["days"]
    clean.post("/backtests", dict(name="bt", key="ma_cross", params={}, symbols=["AAA", "BBB", "CCC"], size=50, start=str(ds[260]), end=str(ds[-1]), risk={}))
    for _ in range(120):
        c = clean.get("/backtests")["current"]
        if c["status"] != "running":
            break
        time.sleep(.25)
    assert c["status"] == "done", c
    r = clean.get(f"/backtests/{c['id']}")["result"]
    assert r["oos"] and r["stress"] and r["verdict"]["label"] and len(r["equity"]) > 300
    clean.post("/backtests", dict(name="x", key="nope", params={}, size=50, risk={}), code=422)


# ---------- backup ----------
def test_backup_roundtrip(clean, market):
    up(clean, "tradebook", tradebook(market["days"]))
    clean.post("/journal", dict(date=str(market["days"][-90]), title="Note", notes="x", trade_id=clean.get("/trades")["rows"][0]["id"]))
    pf = clean.get("/portfolio")["totals"]
    raw = clean.post("/backup", {"passphrase": "long passphrase"}).content
    assert b"INE000A01010" not in raw
    clean.post("/wipe", {"confirm": "DELETE"})
    assert clean.get("/portfolio")["source"] == "none"
    clean("POST", "/restore", 422, files={"file": ("b", raw)}, data={"passphrase": "wrong passphrase"})
    clean("POST", "/restore", files={"file": ("b", raw)}, data={"passphrase": "long passphrase"})
    assert clean.get("/portfolio")["totals"] == pf and clean.get("/journal")["entries"][0]["title"] == "Note"


# ---------- brokers, replies shaped like the official documentation ----------
KITE = {"/portfolio/holdings": [dict(tradingsymbol="AAA", isin="INE000A01010", quantity=8, t1_quantity=2, average_price=90.5, last_price=100)],
        "/portfolio/positions": dict(net=[dict(tradingsymbol="BBB", exchange="NSE", product="MIS", quantity=-3, average_price=200, last_price=190, pnl=30, realised=0, unrealised=30)], day=[]),
        "/trades": [dict(tradingsymbol="AAA", exchange="NSE", transaction_type="BUY", quantity=2, average_price=99, trade_id="77", fill_timestamp="{d} 10:15:00")],
        "/user/margins": dict(equity=dict(net=1234.5, available=dict(cash=1000), utilised=dict(debits=10)))}


def test_zerodha_login_sync_and_dedupe(clean, market, monkeypatch, db):
    d = str(market["days"][-1])
    sent = []

    class R:
        status_code = 200

        def __init__(self, js): self.js = js
        def json(self): return self.js
        def raise_for_status(self): pass

    def get(url, headers=None, params=None, timeout=None):
        sent.append(url)
        js = KITE[url.replace("https://api.kite.trade", "")]
        return R({"data": [x | {"fill_timestamp": x["fill_timestamp"].format(d=d)} for x in js] if url.endswith("/trades") else js})
    monkeypatch.setattr(brokers.httpx, "get", get)
    monkeypatch.setattr(brokers.httpx, "post", lambda url, **k: sent.append(url) or R({"data": {"access_token": "tok-secret"}}))
    clean.put("/brokers/zerodha", dict(api_key="kk-public", api_secret="ss-secret"))
    assert "ss-secret" not in str(clean.get("/brokers")) + str(clean.get("/settings"))
    row = db.query(M.BrokerConn).filter_by(space="real").one()
    assert "ss-secret" not in row.secret
    url = clean.get("/brokers/zerodha/login")["url"]
    assert url.startswith("https://kite.zerodha.com/connect/login")
    from urllib.parse import parse_qs, unquote, urlparse
    state = parse_qs(unquote(parse_qs(urlparse(url).query)["redirect_params"][0]))["state"][0]
    clean.post("/brokers/finish", dict(state="forged", code="abc"), code=400)
    clean.post("/brokers/finish", dict(state=state, code="abc"))
    clean.post("/brokers/zerodha/sync")
    clean.post("/brokers/zerodha/sync")
    assert clean.get("/trades")["total"] == 1
    up(clean, "tradebook", f"symbol,isin,trade_date,exchange,trade_type,quantity,price,trade_id\nAAA,INE000A01010,{d},NSE,buy,2,99,77\n")
    assert clean.get("/trades")["total"] == 1                                                      # the later tradebook has the same trade
    assert clean.get("/positions")["broker"][0]["positions"][0]["symbol"] == "BBB"
    assert not any("order" in u for u in sent)
    assert "tok-secret" not in str(clean.get("/brokers"))
    clean.rm("/brokers/zerodha")


def test_no_order_function_exists():
    import pathlib
    src = pathlib.Path(brokers.__file__).read_text()
    assert "place_order" not in src and "/orders" not in src and "httpx.post" in src and src.count("httpx.post") == 2


# ---------- smaller rules ----------
def test_dividend_repeats_and_revisions():
    from types import SimpleNamespace as N
    f = lambda p, a, d=1: N(symbol="X", ex_date=d, purpose=p, amount=a)  # noqa: E731
    g = lambda *r: sorted(x.amount for x in store.one_dividend_each(r))  # noqa: E731
    assert g(f("DIV - RS 5 PER SH", 5), f("AGM/DIV - RS 5 PER SH", 5)) == [5]
    assert g(f("DIV - RS 5 PER SH", 5), f("SPLDIV - RS 2 PER SH", 2)) == [2, 5]
    assert g(f("DIV - RS 4 PER SH", 4), f("DIV - RS 6 PER SH", 6)) == [6]


def test_holiday_calendar():
    from datetime import date

    from app.market import calendar as cal
    assert not cal.is_trading_day(date(2026, 1, 26)) and not cal.is_trading_day(date(2026, 12, 25)) and cal.is_trading_day(date(2026, 12, 24))


def test_assistant_answers_without_ai_key(clean):
    r = clean.post("/assistant", {"text": "AAA ka trend kya hai?"})
    assert r and "guarantee" not in str(r).lower().replace("guarantee nahi", "")


def simple_gets():
    import re
    from pathlib import Path
    src = "".join((Path(brokers.__file__).parent / "routes" / f"{f}.py").read_text() for f in ("market", "me", "trade"))
    return sorted(set(re.findall(r'@r\.get\("([^"{]+)"\)', src)) - {"/brokers/callback"})


def test_every_simple_get_works_on_an_empty_account(clean):
    bad = {p: s for p in simple_gets() if (s := clean.c.get("/api" + p).status_code) not in (200, 422)}      # 422: needs a query
    assert not bad and len(simple_gets()) > 25


def test_websocket_needs_login_and_sends_prices(clean):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with Api().c.websocket_connect("/ws") as w:
            w.receive_json()
    with clean.c.websocket_connect("/ws", headers={"origin": "http://testserver"}) as w:
        assert w.receive_json()["feed"]["kind"] == "eod"
        w.send_json({"symbols": ["AAA"]})
        assert w.receive_json()["quotes"]["AAA"]["price"] > 0
    with pytest.raises(WebSocketDisconnect):
        with clean.c.websocket_connect("/ws", headers={"origin": "http://evil.example"}) as w:
            w.receive_json()
