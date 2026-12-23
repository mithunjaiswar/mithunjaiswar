"""Features added in 1.1: more brokers, F&O, contract notes, results filings, IPO papers, fund overlap, push, upgrades."""
import io
import json
import struct
from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace as N

import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect, text

from app import brokers, importers, push
from app import models as M
from app.engines import alerts
from app.engines import fo as FO
from app.market import extra, live

from test_api import up


class R:
    def __init__(self, js, code=200, text_=""):
        self.js, self.status_code, self.text, self.content = js, code, text_, text_.encode()

    def json(self): return self.js

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)
        return self


HEAD = "TradDt,FinInstrmTp,FinInstrmId,TckrSymb,FininstrmActlXpryDt,StrkPric,OptnTp,FinInstrmNm,ClsPric,UndrlygPric,SttlmPric,OpnIntrst,NewBrdLotQty\n"


def fo_day(d, rows):
    return extra.parse_fo((HEAD + "".join(f"{d},IDO,{t},{u},{x},{k},{o},{nm},{c},25000,{s},100,65\n" for t, u, x, k, o, nm, c, s in rows)).encode())


# ---------- F&O ----------
def t(c, side, qty, px, d, **k):
    p = FO.parse_name(c)
    return N(id=k.pop("id", 0), contract=c, underlying=p["underlying"], expiry=k.pop("expiry", p["expiry"]), strike=p["strike"], opt=p["opt"], exchange="NSE", side=side, qty=D(qty), price=D(str(px)), date=d, time=None, charges=k.pop("charges", D(0)), order_id=None, source="x")


def test_contract_names():
    p = FO.parse_name("NIFTY2710527350PE")
    assert (p["underlying"], p["expiry"], p["strike"], p["opt"]) == ("NIFTY", date(2027, 1, 5), D(27350), "PE")
    assert FO.parse_name("NIFTY26D2222850CE")["expiry"] == date(2026, 12, 22)
    m = FO.parse_name("NIFTYNXT5027JAN65000CE")
    assert m["underlying"] == "NIFTYNXT50" and m["month"] == (2027, 1) and m["strike"] == 65000
    assert FO.parse_name("M&M27JANFUT")["opt"] is None and FO.parse_name("RELIANCE") is None


def test_fo_long_short_flip_and_expiry():
    a, x = date(2026, 12, 14), date(2026, 12, 22)
    c = "NIFTY26D2225000CE"
    # long 65 then sell 130: closes the long and opens a short, which expires in the money at 25,400
    ts = [t(c, "BUY", 65, 100, a, id=1), t(c, "SELL", 130, 150, a + timedelta(1), id=2)]
    px = {c: [N(date=x, close=390.0, settle=25400.0, spot=25380.0, lot=65)]}
    b = FO.build(ts, px, date(2026, 12, 23), {"fo_exercise_stt_pct": 0})
    assert [(z["direction"], z["gross"], z["how"]) for z in reversed(b["closed"])] == [("long", D("3250.00"), "trade"), ("short", D("-16250.00"), "expiry")]
    assert not b["open"] and b["totals"]["realised"] == D("-13000.00")
    # a long option in the money pays exercise STT on the intrinsic value
    b = FO.build([t(c, "BUY", 65, 100, a)], px, date(2026, 12, 23))
    assert b["closed"][0]["charges"] == D("39.00") and b["closed"][0]["gross"] == 65 * 300
    # out of the money expires at zero
    p = "NIFTY26D2225000PE"
    assert FO.build([t(p, "BUY", 65, 10, a)], {p: px[c]}, date(2026, 12, 23))["closed"][0]["net"] == -650


def test_fo_open_position_without_price_is_unknown_not_zero():
    c = "NIFTY2710525000CE"
    b = FO.build([t(c, "SELL", 65, 200, date(2026, 12, 22), charges=None)], {}, date(2026, 12, 23))
    o = b["open"][0]
    assert o["pnl"] is None and o["price"] is None and b["totals"]["mtm"] is None and "Short option" in o["risk"] and o["max_loss"] is None
    b = FO.build([t(c, "SELL", 65, 200, date(2026, 12, 22))], {c: [N(date=date(2026, 12, 23), close=150.0, settle=150.0, spot=25100.0, lot=65)]}, date(2026, 12, 23))
    assert b["open"][0]["pnl"] == 3250 and b["open"][0]["lots"] == -1


def test_fo_charges_by_hand():
    # sell 65 x 100 = 6,500: brokerage 20, STT 9.75, exchange 2.31, SEBI 0.01, GST 18% of 22.316 = 4.02
    assert FO.charge("CE", "SELL", D(65), D(100)) == D("36.09")
    assert FO.charge("CE", "SELL", D(65), D(100), first=False) == D("12.49")
    # future buy 65 x 25,000 = 16,25,000: brokerage capped 20, exchange 29.74, SEBI 1.63, stamp 32.50, GST 9.25
    assert FO.charge(None, "BUY", D(65), D(25000)) == D("93.12")


def test_resolver_other_spellings(monkeypatch):
    f = fo_day("2026-12-21", [("56998", "NIFTY", "2026-12-29", 25700, "CE", "NIFTY26DEC25700CE", 50, 50), ("1", "NIFTY", "2027-01-05", 25700, "CE", "NIFTY2710525700CE", 60, 60)])
    monkeypatch.setattr(extra, "fo_near", lambda d, ex="NSE", back=7: f)
    d = date(2026, 12, 21)
    for nm in ("NIFTY26DEC25700CE", "NIFTY 29 DEC 25700 CE", "NIFTY29DEC2625700CE", "NIFTY26DEC2925700CE", "OPTIDX NIFTY 29-Dec-2026 25700 CE", "NIFTY 29 Dec ₹25700 Call", "NIFTY-Dec2026-25700-CE"):
        assert (importers.FoResolver()(nm, d) or {}).get("contract") == "NIFTY26DEC25700CE", nm
    assert importers.FoResolver()("anything", d, token="56998")["expiry"] == date(2026, 12, 29)
    assert importers.FoResolver()("NIFTY26DEC99900CE", d) is None


def test_tradebook_with_fo_rows(clean, market, monkeypatch):
    d0 = market["days"][-30]
    x = d0 + timedelta(5)
    nm = f"NIFTY{x:%y}{'123456789OND'[x.month - 1]}{x:%d}25000CE"
    f = {nm: dict(contract=nm, date=x, underlying="NIFTY", expiry=x, strike=25000.0, opt="CE", close=99.0, settle=25100.0, spot=25090.0, oi=1.0, lot=65, token="9")}
    monkeypatch.setattr(extra, "fo_file", lambda d, ex="NSE": f)
    csv = f"symbol,trade_date,exchange,segment,trade_type,quantity,price,trade_id,order_id\nAAA,{d0},NSE,EQ,buy,10,100,1,11\n{nm},{d0},NSE,FO,buy,65,80,2,12\nUSDINR27JAN90CE,{d0},NSE,CDS,buy,1,1,3,13\n"
    r = up(clean, "tradebook", csv)
    assert (r["new"], r["fo_new"], r["error_count"]) == (2, 1, 1)
    assert up(clean, "tradebook", csv)["new"] == 0
    v = clean.get("/fo")
    assert not v["open"] and v["closed"][0]["gross"] == 65 * 20 and v["closed"][0]["how"] == "expiry"
    assert clean.get("/trades")["total"] == 1 and clean.get("/portfolio")["totals"]["realised"] == 0          # equity numbers stay untouched
    n = clean.post("/fo/trades", dict(contract=nm, side="BUY", qty=65, price=10, date=str(d0)))
    clean.rm(f"/fo/trades/{n['id']}")
    assert clean.get("/fo/trades")["total"] == 1


# ---------- contract note ----------
def note_pdf(password=None):
    """A ruled table drawn with raw PDF operators, so no PDF library is needed to build it."""
    rows = [["Order No", "Order Time", "Trade No", "Trade Time", "Security / Contract Description", "Buy(B) / Sell(S)", "Quantity", "Gross Rate / Trade Price Per Unit (Rs)", "Net Total"],
            ["1100", "10:01:00", "501", "10:01:02", "AAA-EQ / INE000A01010", "B", "10", "101.50", "(1015.00)"], ["1101", "11:01:00", "502", "11:01:02", "BBB - EQ", "S", "-4", "250.00", "1000.00"], ["", "", "", "", "Sub Total", "", "6", "", "-15"]]
    xs, y, o = [20, 80, 140, 190, 250, 430, 500, 550, 730, 800], 480, ["BT /F1 9 Tf 20 540 Td (CONTRACT NOTE CUM TAX INVOICE   Trade Date: 14/10/2026) Tj ET"]
    for r in rows:
        for i, c in enumerate(r):
            o.append(f"BT /F1 6 Tf {xs[i] + 2} {y - 12} Td ({c.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj ET")
        o.append(f"20 {y} m 800 {y} l S")
        y -= 20
    o.append(f"20 {y} m 800 {y} l S")
    o += [f"{x} 480 m {x} {y} l S" for x in xs]
    s = "\n".join(o).encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 842 595]/Contents 4 0 R /Resources<</Font<</F1 5 0 R>>>>>>", b"<</Length %d>>stream\n%s\nendstream" % (len(s), s), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    b, off = b"%PDF-1.4\n", []
    for i, x in enumerate(objs, 1):
        off.append(len(b))
        b += b"%d 0 obj\n" % i + x + b"\nendobj\n"
    p = len(b)
    return b + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % x for x in off) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % p


def test_contract_note_pdf(clean, market):
    r = up(clean, "tradebook", note_pdf(), name="cn.pdf", commit=False)
    assert r["pdf"] and [(x["symbol"], x["side"], x["qty"], x["price"], x["date"], x["time"]) for x in r["preview"]] == [("AAA", "BUY", 10, 101.5, "2026-10-14", "10:01:02"), ("BBB", "SELL", 4, 250, "2026-10-14", "11:01:02")]
    assert up(clean, "tradebook", note_pdf(), name="cn.pdf")["new"] == 2
    # the same trades in a later tradebook carry the same trade number
    assert up(clean, "tradebook", "symbol,trade_date,exchange,trade_type,quantity,price,trade_id\nAAA,2026-10-14,NSE,buy,10,101.5,501\n")["new"] == 0
    up(clean, "holdings", note_pdf(), name="cn.pdf", code=422)


# ---------- results, IPO papers, BSE ----------
def xbrl(cons, end="2026-09-30", start="2026-07-01", rev=1000, extra_=""):
    f = lambda k, v, c="OneD": f'<c:{k} contextRef="{c}">{v}</c:{k}>'  # noqa: E731
    return f'''<x xmlns:c="u"><context id="OneD"><entity><identifier>AAA</identifier></entity><period><startDate>{start}</startDate><endDate>{end}</endDate></period></context>
    <context id="FourD"><period><startDate>2026-04-01</startDate><endDate>{end}</endDate></period></context><context id="OneI"><period><instant>{end}</instant></period></context>
    <context id="Seg"><scenario><explicitMember>m</explicitMember></scenario><period><startDate>{start}</startDate><endDate>{end}</endDate></period></context>
    {f("Symbol", "AAA")}{f("NatureOfReportStandaloneConsolidated", "Consolidated" if cons else "Standalone")}{f("RevenueFromOperations", rev)}{f("RevenueFromOperations", 7, "Seg")}{f("FinanceCosts", 50)}{f("ProfitBeforeExceptionalItemsAndTax", 200)}
    {f("DepreciationDepletionAndAmortisationExpense", 30)}{f("ProfitLossForPeriod", 150)}{f("Assets", 5000, "OneI")}{f("Equity", 1, "OneI")}{f("BorrowingsCurrent", 9, "OneI")}{f("RevenueFromOperations", 1900, "FourD")}{extra_}</x>'''.encode()


def test_results_filing(clean, market, db):
    r = extra.parse_results(xbrl(False))
    v = {(x["period"], x["field"]): x["value"] for x in r["rows"]}
    assert v[("Q", "revenue")] == 1000 and v[("Q", "ebit")] == 250 and v[("Q", "ebitda")] == 280 and v[("Q", "net_income")] == 150
    assert not any(k[1] == "total_debt" for k in v)              # only half of the debt was reported: stays unknown
    assert not any(k[0] == "A" for k in v)                       # six months is not a year
    extra.store_results(db, r)
    extra.store_results(db, extra.parse_results(xbrl(True, rev=1500)))
    extra.store_results(db, r)                                   # a late standalone filing never replaces consolidated
    got = clean.get("/results/latest")
    row = next(x for x in got["rows"] if x["symbol"] == "AAA")
    assert row["revenue"] == 1500 and "consolidated" in row["source"]
    assert {x.source for x in db.query(M.Fundamental).filter_by(symbol="AAA", period="Q", period_end=date(2026, 9, 30))} == {"NSE filing (consolidated)"}
    db.query(M.Fundamental).filter_by(symbol="AAA").delete()
    db.commit()


def test_offer_documents(clean, db, monkeypatch):
    rss = b"<rss><channel><item><title/><link/><description> has filled  for its IPO </description><pubDate/></item><item><title>Xyz Foods Limited</title><link>https://nsearchives.nseindia.com/corporate/a.pdf</link><description>Xyz Foods Limited has filled RHP for its IPO </description><pubDate>23-Dec-2026</pubDate></item></channel></rss>"
    sebi = """<tr role='row' class='odd'><td>Dec 18, 2026</td> <td><a href="https://www.sebi.gov.in/filings/x.html"  target="_blank" title="PAPER CO LIMITED - DRHP<br><a href= 'z.pdf'>" class="points">x</a></tr><tr><td>Dec 17, 2026</td><td><a href="https://www.sebi.gov.in/filings/y.html" title="Old Co - Rights Issue">"""
    monkeypatch.setattr(extra.nse, "fetch", lambda *a: rss)
    monkeypatch.setattr(extra.httpx, "get", lambda *a, **k: R({}, text_=sebi))
    extra.offers_update()
    extra.offers_update()
    rows = clean.get("/ipo/documents")["rows"]
    assert [(x["company"], x["doc"], x["source"]) for x in rows] == [("Xyz Foods Limited", extra.DOC["RHP"], "NSE offer documents"), ("PAPER CO LIMITED", extra.DOC["DRHP"], "SEBI public issues")]


def test_bse_index_file():
    raw = b"IndexCode,IndexID,IndexName,PreviousClose,OpenPrice,HighPrice,LowPrice,ClosePrice\n1,SENSEX,BSE SENSEX,82000,82100,82500,81900,82400.5\n2,OTHER,X,1,1,1,1,1\n"
    assert [(x["name"], x["close"]) for x in extra.parse_bse_indices(raw, date(2026, 12, 23))] == [("SENSEX", 82400.5)]


def test_ban_list():
    assert extra.parse_ban(b"Securities in Ban For Trade Date 24-DEC-2026:\n1,AMBUJACEM\n") == dict(date="2026-12-24", symbols=["AMBUJACEM"])


# ---------- brokers ----------
def broker_run(clean, monkeypatch, key, creds, replies, text_=None):
    calls = []

    def get(url, headers=None, params=None, timeout=None):
        calls.append((url, dict(headers or {}), dict(params or {})))
        for k, v in replies.items():
            if url.endswith(k):
                v = v(dict(params or {})) if callable(v) else v
                return v if isinstance(v, R) else R(v)
        return R({}, 404)
    monkeypatch.setattr(brokers.httpx, "get", get)
    clean.put(f"/brokers/{key}", creds)
    return calls


def test_indmoney(clean, market, db, monkeypatch):
    d = f"{date.today()}T10:15:00+05:30"
    f = fo_day(str(date.today()), [("56998", "NIFTY", "2099-12-29", 25700, "CE", "NIFTY99DEC25700CE", 50, 50)])
    monkeypatch.setattr(extra, "fo_near", lambda *a, **k: f)
    ok = lambda x: dict(status="success", data=x)  # noqa: E731
    isin = db.query(M.Instrument).filter_by(symbol="AAA").one().isin
    order = lambda i, s, nm, sg: dict(security_id=i, isin=isin if sg == "EQUITY" else "", name=nm, id="X" + i, exch_order_id="E" + i, txn_type=s, exchange="NSE", segment=sg)  # noqa: E731
    fill = lambda i, q, p, n: dict(fill_id=n, exch_order_id="E" + i, quantity=q, price=p, trade_date=d, trade_serial_no=str(n), scrip_code=i)  # noqa: E731
    calls = broker_run(clean, monkeypatch, "indmoney", dict(access_token="ind-secret"), {
        "/portfolio/holdings": ok([dict(security_id="18", symbol="AAA", isin=isin, total_qty=5, avg_price=90.5)]),
        "/portfolio/positions": ok([dict(security_id="56998", symbol="NIFTY", segment="DERIVATIVE", product="MARGIN", exchange="", drv_expiry_date="12/29/2099 14:00", drv_option_type="CE", drv_strike_price=25700, net_qty=75, avg_price=40, realized_profit=10)]),
        "/order-book": ok([order("18", "BUY", "AAA", "EQUITY"), order("56998", "SELL", "NIFTY 29 DEC 25700 CE", "DERIVATIVE")]),
        "/trade-book": lambda p: ok([fill("18", 5, 90.5, 1), fill("77", 1, 1, 9)] if p["segment"] == "EQUITY" else [fill("56998", 75, 43.55, 2)]),
        "/funds": ok(dict(detailed_avl_balance=dict(eq_cnc=2980.4), withdrawal_balance=2983.47)), "/market/quotes/ltp": ok({"NFO_56998": dict(live_price=50)}),
        "/v1/portfolio": lambda p: ok(dict(holdings=[dict(symbol="VTI", quantity=0.5, avg_price=300, invested_amount=150)], has_more=False)), "/v1/wallet": dict(success=True, data=dict(wallets=[dict(trading_balance=12.5)])),
        "/market/instruments": R({}, text_=f"EXCH,SEGMENT,SECURITY_ID,ISIN\nBSE,E,5,{isin}\nNSE,E,18,{isin}\n"),
        "/market/quotes/full": ok({"NSE_18": dict(live_price=111, prev_close=100, volume=5, day_high=112)}), "/market/historical/5minute": dict(success=True, data=dict(NSE_18=dict(candles=[dict(ts=1782877500, o=1, h=2, l=1, c=2, v=3)])))})
    m = clean.post("/brokers/indmoney/sync")
    assert "1 holdings, 2 new trades, 1 trades" in m["message"]              # the fill without an order has no side: skipped, and said so
    clean.post("/brokers/indmoney/sync")
    assert clean.get("/trades")["total"] == 1 and clean.get("/fo/trades")["total"] == 1
    b = clean.get("/positions")["broker"][0]
    assert b["positions"][0]["pnl"] == 760 and b["us"]["holdings"][0]["symbol"] == "VTI" and float(b["us"]["cash_usd"]) == 12.5
    assert all(h["Authorization"] == "ind-secret" for _, h, _ in calls) and "ind-secret" not in str(clean.get("/brokers"))
    assert not any(u.endswith("/order") or "/order/" in u or "smart" in u for u, _, _ in calls)
    clean.put("/brokers/indmoney", dict(quotes=True))
    monkeypatch.setattr(live, "status", lambda *a: dict(open=True, state="open"))
    q = clean.get("/quotes?symbols=AAA,BBB")
    assert q["AAA"]["price"] == 111 and q["AAA"]["kind"] == "live" and q["BBB"]["kind"] == "eod"
    for k, (a, v, _) in list(brokers._moved.items()):          # the same price and volume for 30 minutes: no longer live
        brokers._moved[k] = (a, v, (live.now_ist() - timedelta(minutes=30)).isoformat())
    assert clean.get("/quotes?symbols=AAA")["AAA"]["stale"]
    c = clean.get("/candles/AAA?tf=5m")
    assert c["source"] == "INDmoney" and len(c["candles"]) == 1
    monkeypatch.setattr(brokers.httpx, "get", lambda *a, **k: R({}, 403))
    clean.post("/brokers/indmoney/sync", code=409)
    clean.rm("/brokers/indmoney")


def test_angel_login_and_sync(clean, market, monkeypatch, db):
    ok = lambda x: dict(status=True, data=x)  # noqa: E731
    calls = broker_run(clean, monkeypatch, "angelone", dict(api_key="ak"), {
        "getHolding": ok([dict(tradingsymbol="AAA-EQ", isin=None, quantity=2, t1quantity=1, averageprice=90, ltp=95)]), "getPosition": ok(None),
        "getTradeBook": ok([dict(exchange="NSE", tradingsymbol="AAA-EQ", transactiontype="BUY", fillprice=90, fillsize=3, fillid="7", orderid="1", filltime="10:00:01")]), "getRMS": ok(dict(net="10", availablecash="10", utiliseddebits="0"))})
    url = clean.get("/brokers/angelone/login")["url"]
    from urllib.parse import parse_qs, urlparse
    st = parse_qs(urlparse(url).query)["state"][0]
    r = clean.c.get("/api/brokers/callback", params=dict(state=st, auth_token="jwt-x", feed_token="f"), follow_redirects=False)
    assert r.headers["location"].startswith("/broker-finish#") and "code=jwt-x" in r.headers["location"]
    clean.post("/brokers/finish", dict(state=st, code="jwt-x"))
    assert "1 holdings, 1 new" in clean.post("/brokers/angelone/sync")["message"]
    assert clean.get("/trades")["rows"][0]["symbol"] == "AAA" and calls[0][1]["Authorization"] == "Bearer jwt-x"
    clean.rm("/brokers/angelone")


def test_groww_upstox_dhan(clean, market, monkeypatch, db):
    pay = lambda **k: dict(status="SUCCESS", payload=k)  # noqa: E731
    broker_run(clean, monkeypatch, "groww", dict(access_token="g"), {
        "/holdings/user": pay(holdings=[dict(isin=None, trading_symbol="AAA", quantity=4, average_price=80)]), "/positions/user": pay(positions=[]),
        "/order/list": lambda p: pay(order_list=[dict(groww_order_id="G1", filled_quantity=4), dict(groww_order_id="G2", filled_quantity=0)] if p["segment"] == "CASH" else []),
        "/order/trades/G1": pay(trade_list=[dict(price=80, isin=None, quantity=4, groww_order_id="G1", groww_trade_id="T1", exchange_trade_id="E1", trading_symbol="AAA", exchange="NSE", transaction_type="BUY", trade_date_time="2026-12-22T10:00:00")])})
    assert "1 new" in clean.post("/brokers/groww/sync")["message"]
    ok = lambda x: dict(data=x)  # noqa: E731
    broker_run(clean, monkeypatch, "upstox", dict(api_key="a", api_secret="b"), {
        "long-term-holdings": ok([dict(trading_symbol="BBB", isin=None, quantity=1, average_price=10, last_price=11)]), "short-term-positions": ok([]),
        "get-trades-for-day": ok([dict(trading_symbol="BBB", exchange="NSE", transaction_type="SELL", quantity=1, average_price=11, trade_id="9", exchange_timestamp="22-Dec-2026 10:00:00")]), "get-funds-and-margin": ok(dict(equity=dict(available_margin=5, used_margin=1)))})
    row = db.query(M.BrokerConn).filter_by(broker="upstox").one()
    from app.security import decrypt, encrypt
    row.secret = encrypt(decrypt(row.secret) | {"access_token": "u"})
    db.commit()
    assert "1 new" in clean.post("/brokers/upstox/sync")["message"]
    broker_run(clean, monkeypatch, "dhan", dict(client_id="1", access_token="d"), {
        "/holdings": [dict(tradingSymbol="CCC", totalQty=3, avgCostPrice=5)], "/positions": [], "/fundlimit": dict(availabelBalance=1, utilizedAmount=0, sodLimit=1),
        "/trades": [dict(tradingSymbol="CCC", exchangeSegment="NSE_EQ", transactionType="BUY", tradedQuantity=3, tradedPrice=5, exchangeTradeId="1", exchangeTime="2026-12-22 10:00:00"),
                    dict(tradingSymbol="JUNK-Dec2026-1-CE", exchangeSegment="NSE_FNO", transactionType="BUY", tradedQuantity=3, tradedPrice=5, exchangeTradeId="2", exchangeTime="2026-12-22 10:00:00")]})
    assert "1 new trades, 1 trades" in clean.post("/brokers/dhan/sync")["message"]
    assert {x["symbol"] for x in clean.get("/trades")["rows"]} == {"AAA", "BBB", "CCC"}            # the unknown option did not become a share trade
    for b in ("groww", "upstox", "dhan"):
        clean.rm(f"/brokers/{b}")


# ---------- fund overlap ----------
def amc(rows, frac=False):
    b = io.BytesIO()
    pd.DataFrame([["Axyz Large Cap Fund", None, None, None], ["Name of the Instrument", "ISIN", "Industry", "% to Net Assets"], *[[n, i, "Banks", p / 100 if frac else p] for n, i, p in rows], ["Total", None, None, 100]]).to_excel(b, header=False, index=False, sheet_name="S1")
    return b.getvalue()


def test_fund_overlap(clean, market, db):
    db.merge(M.MFNav(code="900001", name="Axyz Large Cap Fund - Direct", house="Axyz", nav=D(10), date=date(2026, 12, 22), category="x"))
    db.commit()
    clean.post("/mf", dict(code="900001", units=100, invested=900, folio=""))
    I = [f"INE00{k}A01010" for k in range(1, 6)]
    post = lambda b, **k: clean.c.post("/api/mf/portfolio", files={"file": ("p.xlsx", b)}, data=k)  # noqa: E731
    a = amc([("A Ltd", I[0], 10), ("B Ltd", I[1], 20), ("C Ltd", I[2], 30)])
    s = post(a).json()["sheets"]
    assert s[0]["holdings"] == 3 and s[0]["total_pct"] == 60
    assert post(a, sheet="S1", code="900001").status_code == 200
    assert post(a, sheet="S1", code="111").status_code == 422
    b = amc([("A Ltd", I[0], 5), ("B Ltd", I[1], 25), ("E Ltd", I[4], 40)], frac=True)
    assert post(b, sheet="S1").status_code == 200
    o = clean.get("/mf/overlap")
    assert float(o["pairs"][0]["overlap"]) == 25 and o["pairs"][0]["common"] == 2             # min(10,5) + min(20,25)
    assert [(x["name"], float(x["value"])) for x in o["exposure"]] == [("C Ltd", 300), ("B Ltd", 200), ("A Ltd", 100)]
    assert post(b"junk").status_code == 422


# ---------- push, email, telegram ----------
def test_push_encryption_rfc8291_vector():
    from cryptography.hazmat.primitives.asymmetric import ec
    eph = ec.derive_private_key(int.from_bytes(push.unb("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    out = push.encrypt(b"When I grow up, I want to be a watermelon", "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg", eph, push.unb("DGv6ra1nlYgDCS1FRnbzlw"))
    assert push.b64(out) == "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"


def test_push_devices_and_delivery(clean, db, monkeypatch):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ua = ec.generate_private_key(ec.SECP256R1())
    sub = dict(p256dh=push.b64(push.raw_pub(ua.public_key())), auth=push.b64(b"0" * 16), device="Test")
    for bad in ("https://evil.example.com/x", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.com/x", "https://127.0.0.1/x", "https://a@fcm.googleapis.com/x"):
        clean.post("/push", sub | dict(endpoint=bad), code=422)
    clean.post("/push", sub | dict(endpoint="https://fcm.googleapis.com/fcm/send/abc"))
    got = []
    monkeypatch.setattr(push.httpx, "post", lambda url, content=None, headers=None, timeout=None: got.append((url, content, headers)) or R({}, 201))
    assert clean.post("/alerts/run/test")["push"] == "sent to 1"
    url, body, hd = got[0]
    # what the browser does: derive the same keys and read the message
    salt, n = body[:16], struct.unpack("!IB", body[16:21])[1]
    srv = body[21:21 + n]
    ikm = push._hkdf(b"0" * 16, ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), srv)), b"WebPush: info\0" + push.raw_pub(ua.public_key()) + srv, 32)
    msg = AESGCM(push._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\0", 16)).decrypt(push._hkdf(salt, ikm, b"Content-Encoding: nonce\0", 12), body[21 + n:], None)
    assert json.loads(msg[:-1])["title"] == "Test notification"
    tok, key = hd["Authorization"].removeprefix("vapid t=").split(", k=")
    a, b, s = tok.split(".")
    raw = push.unb(s)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb(key)).verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{a}.{b}".encode(), ec.ECDSA(hashes.SHA256()))
    assert json.loads(push.unb(b))["aud"] == "https://fcm.googleapis.com"
    monkeypatch.setattr(push.httpx, "post", lambda *a, **k: R({}, 410))
    clean.post("/alerts/run/test")
    assert not clean.get("/push")["devices"]                       # a browser that unsubscribed is forgotten


def test_email_and_telegram_delivery(monkeypatch):
    """A local SMTP conversation and a captured Telegram call: proves what is sent, not that a provider accepts it."""
    sent = []

    class SMTP:
        def __init__(self, host, port, timeout): sent.append((host, port))
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): sent.append("tls")
        def login(self, u, p): sent.append((u, p))
        def send_message(self, m): sent.append((m["To"], m["Subject"], m.get_content().strip()))
    for k, v in dict(SMTP_HOST="smtp.test", SMTP_USER="u", SMTP_PASSWORD="p", TELEGRAM_BOT_TOKEN="tok").items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(alerts.smtplib, "SMTP", SMTP)
    posts = []
    monkeypatch.setattr(alerts.httpx, "post", lambda url, json=None, timeout=None: posts.append((url, json)) or R({}))
    on = dict(email_on=True, email="a@example.com", telegram_on=True, telegram_chat="42")
    assert alerts.deliver(on, "T", "B") == dict(email="sent", telegram="sent")
    assert sent == [("smtp.test", 587), "tls", ("u", "p"), ("a@example.com", "[TradeMind] T", "B")] and posts == [("https://api.telegram.org/bottok/sendMessage", dict(chat_id="42", text="T\nB"))]
    sent.clear()
    assert alerts.deliver(on | dict(email_on=False, telegram_on=False), "T", "B") == {} and not sent           # keys alone never switch delivery on


# ---------- upgrade of an older database ----------
def test_old_database_gets_missing_columns():
    from sqlalchemy import Column, Integer, MetaData, String, Table

    from app.db import add_missing_columns
    e = create_engine("sqlite://", poolclass=__import__("sqlalchemy").pool.StaticPool)
    with e.begin() as c:
        c.execute(text("create table a (id integer primary key)"))
        c.execute(text("insert into a values (1)"))
    m = MetaData()
    Table("a", m, Column("id", Integer, primary_key=True), Column("note", String(20)), Column("kind", String(9), default="x'y", nullable=False))
    Table("b", m, Column("id", Integer, primary_key=True))
    assert add_missing_columns(e, m) == ["a.note", "a.kind"] and add_missing_columns(e, m) == []
    with e.begin() as c:
        assert c.execute(text("select id, note, kind from a")).all() == [(1, None, "x'y")]
    assert not inspect(e).has_table("b")
    Table("a2", m, Column("id", Integer, primary_key=True), Column("must", Integer, nullable=False))
    with e.begin() as c:
        c.execute(text("create table a2 (id integer primary key)"))
    with pytest.raises(RuntimeError):
        add_missing_columns(e, m)


# ---------- Claude wording ----------
def test_claude_wording_accepts_only_known_numbers(monkeypatch):
    import anthropic

    from app.engines import assistant
    calls, reply = [], {}

    class Fake:
        def __init__(self, **k):
            self.beta = N(messages=N(create=lambda **kw: calls.append(kw) or N(content=[N(type="text", text=reply["t"])], stop_reason=reply.get("stop", "end_turn"))))
    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    res = dict(lines=["Loss ₹1,250 hai"], facts=dict(loss=1250), sources=[])
    reply["t"] = "Aaj ₹1,250 ka loss hua."
    assert assistant.polish("kyun?", res)["lines"] == ["Aaj ₹1,250 ka loss hua."] and "1250" in calls[0]["messages"][0]["content"]
    reply["t"] = "Kal 4800 ho jayega."                      # an invented number
    out = assistant.polish("kyun?", res)
    assert out["lines"] == res["lines"] and "hata diya" in out["llm_note"]
    reply.update(t="Aaj", stop="max_tokens")
    assert assistant.polish("kyun?", res)["lines"] == res["lines"]
