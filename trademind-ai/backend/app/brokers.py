"""Read-only broker connections. There is deliberately no order-placement function in this module or this app.

Endpoints checked against official docs on 23-Dec-2026: kite.trade/docs/connect/v3, upstox.com/developer, dhanhq.co/docs/v2,
api-docs.indstocks.com (INDmoney), groww.in/trade-api/docs. Angel One follows its official Python SDK (its docs site was not reachable).
"""
import hashlib
import logging
from datetime import date, datetime
from decimal import Decimal as D
from urllib.parse import quote, urlencode

import httpx
from sqlalchemy import select

from .config import IST, PUBLIC_URL
from .db import utcnow
from .models import BrokerConn, BrokerHolding, FoTrade, Trade
from .security import decrypt

log = logging.getLogger("trademind.broker")
CB = PUBLIC_URL + "/api/brokers/callback"
BROKERS = {
    "indmoney": dict(name="INDmoney (INDstocks)", fields=["access_token"], login=False, quotes=True, docs="https://api-docs.indstocks.com/", cost="API free hai (INDmoney ki site ke anusaar), live quotes aur intraday candles bhi isi mein", token_url="https://www.indstocks.com/app/api-trading/access-tokens",
                     note="indstocks.com par login karke Access token banayein aur yahan paste karein. Token agle din subah 7 baje expire hota hai, isliye roz naya chahiye. Sirf padhne ke liye static IP nahi chahiye."),
    "zerodha": dict(name="Zerodha (Kite Connect)", fields=["api_key", "api_secret"], login=True, quotes=True, docs="https://kite.trade/docs/connect/v3/",
                    cost="Personal plan free (portfolio, orders); Connect plan ₹500/month (live + historical data)", note="Access token roz subah expire hota hai: rozana ek baar login karna padta hai (exchange rule)."),
    "upstox": dict(name="Upstox", fields=["api_key", "api_secret"], login=True, quotes=False, docs="https://upstox.com/developer/api-documentation/", cost="Broker ki website par current pricing dekhein", note="Token roz expire hota hai."),
    "dhan": dict(name="Dhan", fields=["client_id", "access_token"], login=False, quotes=False, docs="https://dhanhq.co/docs/v2/", cost="Trading API free (DhanHQ site ke anusaar); Data API alag se paid", note="Access token Dhan web se generate karke yahan save karein."),
    "angelone": dict(name="Angel One (SmartAPI)", fields=["api_key"], login=True, quotes=False, docs="https://smartapi.angelbroking.com/docs", cost="Broker ki website par current pricing dekhein", note="SmartAPI app ka API key chahiye. Login Angel One ke apne page par hota hai. Session roz expire hota hai."),
    "groww": dict(name="Groww", fields=["access_token"], login=False, quotes=False, docs="https://groww.in/trade-api/docs", cost="Groww Trade API ka alag paid subscription hai", token_url="https://groww.in/trade-api/api-keys", note="Groww ke API keys page se Access token banakar paste karein. Token roz subah 6 baje expire hota hai."),
}
UNSUPPORTED = {"Koi aur broker": "Us broker ki tradebook ya holdings CSV/Excel file Settings > Import se daalein."}


def _get(url, headers, params=None):
    r = httpx.get(url, headers=headers, params=params, timeout=20)
    if r.status_code in (401, 403):
        raise PermissionError("Broker session expire ho gaya ya permission nahi hai. Dobara login karein ya naya token save karein.")
    r.raise_for_status()
    return r.json()


def login_url(broker, cred, state):
    if broker == "zerodha":
        return f"https://kite.zerodha.com/connect/login?v=3&api_key={quote(cred['api_key'])}&redirect_params={quote(urlencode({'state': state}))}"
    if broker == "upstox":
        return "https://api.upstox.com/v2/login/authorization/dialog?" + urlencode(dict(response_type="code", client_id=cred["api_key"], redirect_uri=CB, state=state))
    if broker == "angelone":
        return "https://smartapi.angelone.in/publisher-login?" + urlencode(dict(api_key=cred["api_key"], state=state))
    raise ValueError("Is broker mein login redirect nahi hota")


def exchange(broker, cred, code) -> dict:
    if broker == "angelone":            # the publisher login returns the session token itself
        return cred | {"access_token": code, "token_at": utcnow().isoformat()}
    if broker == "zerodha":
        ck = hashlib.sha256((cred["api_key"] + code + cred["api_secret"]).encode()).hexdigest()
        r = httpx.post("https://api.kite.trade/session/token", data=dict(api_key=cred["api_key"], request_token=code, checksum=ck), headers={"X-Kite-Version": "3"}, timeout=20)
        r.raise_for_status()
        tok = r.json()["data"]["access_token"]
    else:
        r = httpx.post("https://api.upstox.com/v2/login/authorization/token", data=dict(code=code, client_id=cred["api_key"], client_secret=cred["api_secret"], redirect_uri=CB, grant_type="authorization_code"),
                       headers={"accept": "application/json"}, timeout=20)
        r.raise_for_status()
        tok = r.json()["access_token"]
    return cred | {"access_token": tok, "token_at": utcnow().isoformat()}


def _kh(c):
    return {"X-Kite-Version": "3", "Authorization": f"token {c['api_key']}:{c['access_token']}"}


def fetch(broker, c) -> dict:
    """Normalised holdings, positions, today's trades and funds."""
    n = lambda x: D(str(x or 0))  # noqa: E731
    if broker == "zerodha":
        u, hd = "https://api.kite.trade", _kh(c)
        hs, ps, ts, mg = (_get(u + p, hd)["data"] for p in ("/portfolio/holdings", "/portfolio/positions", "/trades", "/user/margins"))
        eq = mg.get("equity", {})
        return dict(holdings=[dict(symbol=x["tradingsymbol"], isin=x["isin"], qty=n(x["quantity"]) + n(x.get("t1_quantity")), avg=n(x["average_price"]), ltp=n(x["last_price"])) for x in hs],
                    positions=[dict(symbol=x["tradingsymbol"], exchange=x["exchange"], product=x["product"], qty=n(x["quantity"]), avg=n(x["average_price"]), ltp=n(x["last_price"]), pnl=n(x["pnl"]), realised=n(x.get("realised")), unrealised=n(x.get("unrealised"))) for x in ps["net"]],
                    trades=[dict(symbol=x["tradingsymbol"], exchange=x["exchange"], side=x["transaction_type"], qty=n(x["quantity"]), price=n(x["average_price"]), id=str(x["trade_id"]), at=str(x["fill_timestamp"])) for x in ts],
                    funds=dict(available=str(eq.get("net")), used=str(eq.get("utilised", {}).get("debits")), cash=str(eq.get("available", {}).get("cash"))))
    if broker == "upstox":
        u, hd = "https://api.upstox.com/v2", {"Authorization": f"Bearer {c['access_token']}", "Accept": "application/json"}
        hs, ps, ts, mg = (_get(u + p, hd)["data"] for p in ("/portfolio/long-term-holdings", "/portfolio/short-term-positions", "/order/trades/get-trades-for-day", "/user/get-funds-and-margin"))
        eq = mg.get("equity", {})
        return dict(holdings=[dict(symbol=x["trading_symbol"], isin=x["isin"], qty=n(x["quantity"]) + n(x.get("t1_quantity")), avg=n(x["average_price"]), ltp=n(x["last_price"])) for x in hs],
                    positions=[dict(symbol=x["trading_symbol"], exchange=x["exchange"], product=x["product"], qty=n(x["quantity"]), avg=n(x.get("average_price")), ltp=n(x["last_price"]), pnl=n(x["pnl"]), realised=n(x.get("realised")), unrealised=n(x.get("unrealised"))) for x in ps],
                    trades=[dict(symbol=x["trading_symbol"], exchange=x["exchange"], side=x["transaction_type"], qty=n(x["quantity"]), price=n(x["average_price"]), id=str(x["trade_id"]), at=str(x.get("exchange_timestamp") or x["order_timestamp"])) for x in ts],
                    funds=dict(available=str(eq.get("available_margin")), used=str(eq.get("used_margin")), cash=None))
    if broker == "dhan":
        u, hd = "https://api.dhan.co/v2", {"access-token": c["access_token"], "client-id": c["client_id"], "Accept": "application/json"}
        hs, ps, ts, mg = (_get(u + p, hd) for p in ("/holdings", "/positions", "/trades", "/fundlimit"))
        return dict(holdings=[dict(symbol=x["tradingSymbol"], isin=x.get("isin"), qty=n(x["totalQty"]), avg=n(x["avgCostPrice"]), ltp=n(x.get("lastTradedPrice"))) for x in hs],
                    positions=[dict(symbol=x["tradingSymbol"], exchange=x["exchangeSegment"], product=x["productType"], qty=n(x["netQty"]), avg=n(x["costPrice"]), ltp=None, pnl=n(x["realizedProfit"]) + n(x["unrealizedProfit"]), realised=n(x["realizedProfit"]), unrealised=n(x["unrealizedProfit"])) for x in ps],
                    trades=[dict(symbol=x["tradingSymbol"], exchange=x["exchangeSegment"], side=x["transactionType"], qty=n(x["tradedQuantity"]), price=n(x["tradedPrice"]), id=str(x["exchangeTradeId"]), token=str(x.get("securityId") or ""), at=str(x["exchangeTime"])) for x in ts],
                    funds=dict(available=str(mg.get("availabelBalance")), used=str(mg.get("utilizedAmount")), cash=str(mg.get("sodLimit"))))
    if broker == "indmoney":
        return _indmoney(c)
    if broker == "angelone":
        # The SDK sends these client headers; this app does not reveal the machine's real address or MAC.
        u, hd = "https://apiconnect.angelone.in/rest/secure/angelbroking", {"Authorization": f"Bearer {c['access_token']}", "X-PrivateKey": c["api_key"], "X-UserType": "USER", "X-SourceID": "WEB", "X-ClientLocalIP": "127.0.0.1", "X-ClientPublicIP": "127.0.0.1", "X-MACAddress": "00:00:00:00:00:00", "Accept": "application/json", "Content-Type": "application/json"}

        def ag(p):
            js = _get(u + p, hd)
            if not js.get("status"):
                if str(js.get("errorcode", "")).startswith("AG8"):
                    raise PermissionError("Angel One session expire ho gaya. Dobara login karein.")
                raise ValueError("Angel One ne data nahi diya")
            return js.get("data") or []
        hs, ps, ts, mg = (ag(p) for p in ("/portfolio/v1/getHolding", "/order/v1/getPosition", "/order/v1/getTradeBook", "/user/v1/getRMS"))
        mg = mg or {}
        return dict(holdings=[dict(symbol=x["tradingsymbol"], isin=x.get("isin"), qty=n(x["quantity"]) + n(x.get("t1quantity")), avg=n(x["averageprice"]), ltp=n(x.get("ltp"))) for x in hs],
                    positions=[dict(symbol=x["tradingsymbol"], exchange=x["exchange"], product=x["producttype"], qty=n(x["netqty"]), avg=n(x.get("avgnetprice") or x.get("netprice")), ltp=n(x.get("ltp")), pnl=n(x.get("pnl")), realised=n(x.get("realised")), unrealised=n(x.get("unrealised"))) for x in ps],
                    trades=[dict(symbol=x["tradingsymbol"], exchange=x["exchange"], side=x["transactiontype"].upper(), qty=n(x["fillsize"]), price=n(x["fillprice"]), id=str(x["fillid"]), order=str(x.get("orderid") or ""), at=f"{datetime.now(IST):%Y-%m-%d} {x['filltime']}") for x in ts],
                    funds=dict(available=mg.get("net"), used=mg.get("utiliseddebits"), cash=mg.get("availablecash")))
    if broker == "groww":
        u, hd = "https://api.groww.in/v1", {"Authorization": f"Bearer {c['access_token']}", "X-API-VERSION": "1.0", "Accept": "application/json"}
        hs, ps, ts = _get(u + "/holdings/user", hd)["payload"]["holdings"], [], []
        for seg in ("CASH", "FNO"):
            ps += [x | {"seg": seg} for x in _get(u + "/positions/user", hd, dict(segment=seg))["payload"].get("positions") or []]
            od = _get(u + "/order/list", hd, dict(segment=seg, page=0, page_size=100))["payload"].get("order_list") or []
            for o in [o for o in od if (o.get("filled_quantity") or 0) > 0][:60]:
                ts += [x | {"seg": seg} for x in _get(f"{u}/order/trades/{quote(o['groww_order_id'])}", hd, dict(segment=seg, page=0, page_size=50))["payload"].get("trade_list") or []]
        ex = lambda x: x["exchange"] + ("_FO" if x["seg"] == "FNO" else "")  # noqa: E731
        return dict(holdings=[dict(symbol=x["trading_symbol"], isin=x.get("isin"), qty=n(x["quantity"]), avg=n(x["average_price"]), ltp=None) for x in hs],
                    positions=[dict(symbol=x["trading_symbol"], exchange=ex(x), product=x.get("product"), qty=n(x["quantity"]), avg=n(x.get("net_price")), ltp=None, pnl=None, realised=n(x.get("realised_pnl")), unrealised=None) for x in ps],
                    trades=[dict(symbol=x["trading_symbol"], exchange=ex(x), isin=x.get("isin"), side=x["transaction_type"], qty=n(x["quantity"]), price=n(x["price"]), id=str(x.get("exchange_trade_id") or x["groww_trade_id"]), order=str(x.get("groww_order_id") or ""), at=str(x["trade_date_time"])) for x in ts],
                    funds=dict(available=None, used=None, cash=None))
    raise ValueError("Unknown broker")


# ---------- INDmoney ----------
IND = "https://api.indstocks.com"


def _ih(c):
    return {"Authorization": c["access_token"], "Accept": "application/json"}


def _indmoney(c) -> dict:
    n = lambda x: D(str(x or 0))  # noqa: E731
    hd = _ih(c)
    hs, ps, od, fd = (_get(IND + p, hd).get("data") or [] for p in ("/portfolio/holdings", "/portfolio/positions", "/order-book", "/funds"))
    fills = {s: _get(IND + "/trade-book", hd, dict(segment=s)).get("data") or [] for s in ("EQUITY", "DERIVATIVE")}
    by = {o["exch_order_id"]: o for o in od if o.get("exch_order_id")}
    trades, lost = [], 0
    for seg, rows in fills.items():
        for t in rows:                    # the trade book has no buy/sell side: it comes from the matching order
            o = by.get(t["exch_order_id"])
            if not o or o.get("txn_type") not in ("BUY", "SELL"):
                lost += 1
                continue
            trades.append(dict(symbol=o["name"], isin=o.get("isin") or None, exchange=(o.get("exchange") or "NSE") + ("_FO" if seg == "DERIVATIVE" else ""), token=str(t["scrip_code"]), side=o["txn_type"], qty=n(t["quantity"]), price=n(t["price"]), id=str(t["trade_serial_no"] or t["fill_id"]), order=str(o["id"]), at=t["trade_date"]))

    def code(p):
        fo = p["segment"] == "DERIVATIVE"
        bse = p.get("exchange") == "BSE" or (fo and not p.get("exchange") and p["symbol"] in ("SENSEX", "BANKEX"))
        return ("MCX" if p["segment"] == "COMMODITY" else ("BFO" if bse else "NFO") if fo else "BSE" if bse else "NSE") + "_" + str(p["security_id"])
    lp = {}
    if live_pos := [p for p in ps if p.get("net_qty")]:
        try:
            lp = _get(IND + "/market/quotes/ltp", hd, {"scrip-codes": ",".join(code(p) for p in live_pos[:900])}).get("data") or {}
        except Exception as e:  # noqa: BLE001 - positions still show, only without a last price
            log.warning("indmoney ltp: %s", type(e).__name__)
    pos = []
    for p in ps:
        q, l = n(p["net_qty"]), lp.get(code(p), {}).get("live_price")
        un = (D(str(l)) - n(p["avg_price"])) * q if l and q else D(0) if not q else None
        nm = " ".join(str(x) for x in (p["symbol"], (p.get("drv_expiry_date") or "")[:10], f"{float(p['drv_strike_price']):g}" if p.get("drv_strike_price") else "", p.get("drv_option_type") or ("FUT" if p["segment"] != "EQUITY" else "")) if x)
        pos.append(dict(symbol=nm, exchange=p.get("exchange") or code(p)[:3], product=p.get("product"), qty=q, avg=n(p["avg_price"]), ltp=D(str(l)) if l else None, realised=n(p.get("realized_profit")), unrealised=un, pnl=None if un is None else un + n(p.get("realized_profit"))))
    fd = fd or {}
    out = dict(holdings=[dict(symbol=x["symbol"], isin=x["isin"], qty=n(x["total_qty"]), avg=n(x["avg_price"]), ltp=None) for x in hs], positions=pos, trades=trades, lost=lost,
               funds=dict(available=(fd.get("detailed_avl_balance") or {}).get("eq_cnc"), used=None, cash=fd.get("withdrawal_balance")))
    out["us"] = _ind_us(hd)
    return out


def _ind_us(hd) -> dict | None:
    """US stocks in dollars. An account without them, or a failure here, never blocks the Indian sync."""
    u, rows, off, more = "https://api.indmoney.com/global/v1", [], 0, True
    try:
        for _ in range(5):               # documented limits: 10 rows a page, 10 calls a minute
            d = _get(u + "/portfolio", hd, dict(is_active="true", limit=10, offset=off))["data"]
            rows += d["holdings"]
            more = bool(d.get("has_more"))
            if not more:
                break
            off = d["next_offset"]
        w = _get(u + "/wallet", hd)["data"]["wallets"]
    except Exception as e:  # noqa: BLE001
        log.info("indmoney global: %s", type(e).__name__)
        return None
    if not rows and not w:
        return None
    return dict(holdings=[dict(symbol=x["symbol"], qty=D(str(x["quantity"])), avg_usd=D(str(x["avg_price"])), invested_usd=None if x.get("invested_amount") is None else D(str(x["invested_amount"]))) for x in rows], cash_usd=sum((D(str(x["trading_balance"])) for x in w), D(0)), partial=more)


def ind_ids(db, c=None) -> dict:
    """symbol -> INDstocks instrument id, from their instrument file. Refreshed at sync, matched by ISIN."""
    import csv
    import io

    from .market.store import kv_get, kv_set
    from .models import Instrument
    if c is None:
        return (kv_get(db, "ind_ids") or {}).get("ids", {})
    r = httpx.get(IND + "/market/instruments", params=dict(source="equity"), headers=_ih(c), timeout=60)
    r.raise_for_status()
    isin = {i.isin: i.symbol for i in db.scalars(select(Instrument)) if i.isin}
    ids = {isin[x["ISIN"]]: x["SECURITY_ID"] for x in csv.DictReader(io.StringIO(r.text)) if x.get("EXCH") == "NSE" and x.get("ISIN") in isin}
    if ids:
        kv_set(db, "ind_ids", dict(ids=ids, date=str(date.today())))
    return ids


def ind_candles(db, user_id, symbol, minutes: int, days: int) -> list[dict]:
    conn, sid = quote_broker(db, user_id), ind_ids(db).get(symbol)
    if not conn or conn.broker != "indmoney" or not sid:
        return []
    now = datetime.now(IST).timestamp()
    out, c, step = {}, decrypt(conn.secret), 7
    for k in range(0, days, step):
        a, b = int((now - min(days, k + step) * 86400) * 1000), int((now - k * 86400) * 1000)
        js = _get(f"{IND}/market/historical/{minutes}minute", _ih(c), {"scrip-codes": f"NSE_{sid}", "start_time": a, "end_time": b})
        for x in ((js.get("data") or {}).get(f"NSE_{sid}") or {}).get("candles") or []:
            out[x["ts"]] = dict(time=x["ts"], open=x["o"], high=x["h"], low=x["l"], close=x["c"], volume=x.get("v") or 0)
    return [out[k] for k in sorted(out)]


_moved: dict[str, tuple] = {}       # symbol -> (price, volume, when this app first saw that pair)


def ind_quotes(db, conn, symbols) -> dict:
    """INDstocks sends no quote time. A quote is therefore dated from when its price or volume last changed,
    so a frozen feed or an untraded stock turns stale instead of looking live forever."""
    ids = ind_ids(db)
    code = {f"NSE_{ids[s]}": s for s in symbols[:900] if s in ids}
    if not code:
        return {}
    at, out = datetime.now(IST).isoformat(), {}
    for k, q in (_get(IND + "/market/quotes/full", _ih(decrypt(conn.secret)), {"scrip-codes": ",".join(code)}).get("data") or {}).items():
        p, pc = q.get("live_price"), q.get("prev_close")
        if k not in code or not p or not q.get("volume"):         # no trade today: the end-of-day price is the honest one
            continue
        if _moved.get(k, (0, 0, 0))[:2] != (p, q["volume"]):
            _moved[k] = (p, q["volume"], at)
        out[code[k]] = dict(symbol=code[k], price=p, prev_close=pc, open=q.get("day_open"), high=q.get("day_high"), low=q.get("day_low"), volume=q.get("volume"), change=round(p - pc, 2) if pc else None, pct=round((p / pc - 1) * 100, 2) if pc else None,
                            as_of=_moved[k][2], kind="live", source="INDmoney", stale=False, upper_circuit=q.get("upper_circuit"), lower_circuit=q.get("lower_circuit"))
    return out


def sync(db, conn: BrokerConn) -> dict:
    from .importers import Resolver, h
    try:
        data = fetch(conn.broker, decrypt(conn.secret))
    except Exception as e:
        conn.status, conn.message = "error", str(e)[:380] if isinstance(e, PermissionError) else f"Sync fail: {type(e).__name__}"
        db.commit()
        raise
    rs = Resolver(db)
    old = {x.symbol: x for x in db.scalars(select(BrokerHolding).where(BrokerHolding.user_id == conn.user_id, BrokerHolding.space == conn.space, BrokerHolding.source == conn.broker))}
    for x in data["holdings"]:
        x["symbol"] = rs(x["symbol"], x["isin"])
        if x["qty"] <= 0:
            continue
        o = old.pop(x["symbol"], None)
        if o:
            o.qty, o.avg_price, o.as_of = x["qty"], x["avg"], date.today()
        else:
            db.add(BrokerHolding(user_id=conn.user_id, space=conn.space, symbol=x["symbol"], isin=x["isin"], qty=x["qty"], avg_price=x["avg"], source=conn.broker, as_of=date.today()))
    for o in old.values():
        db.delete(o)
    from .importers import FoResolver, day, tm
    fr = FoResolver()
    have, new, skipped = {m: set(db.scalars(select(m.dedupe).where(m.user_id == conn.user_id, m.space == conn.space))) for m in (Trade, FoTrade)}, 0, data.get("lost", 0)
    for t in data["trades"]:
        exn = str(t["exchange"]).upper()
        fo = any(x in exn for x in ("FO", "FNO"))
        if not exn.startswith(("NSE", "BSE", "NFO", "BFO")):        # commodity and currency are not supported
            skipped += 1
            continue
        d = day(t["at"]) or datetime.now(IST).date()
        ex = "BSE" if exn.startswith("B") else "NSE"
        base = dict(user_id=conn.user_id, space=conn.space, exchange=ex, side=t["side"], qty=t["qty"], price=t["price"], date=d, time=tm(t["at"]), source=conn.broker)
        if fo:
            if not (k := fr(t["symbol"], d, ex, token=t.get("token"))):
                skipped += 1
                continue
            m, row = FoTrade, base | k | dict(order_id=(t.get("order") or None), dedupe=h("id", ex, d, k["contract"], t["side"], t["id"]))
        else:
            sym = rs(t["symbol"], t.get("isin"), d)
            m, row = Trade, base | dict(symbol=sym, dedupe=h("id", ex, d, sym, t["side"], t["id"]))        # same key as a later tradebook import: no duplicates
        if row["dedupe"] not in have[m]:
            have[m].add(row["dedupe"])
            new += 1
            db.add(m(**row))
    if conn.broker == "indmoney":
        try:
            ind_ids(db, decrypt(conn.secret))
        except Exception as e:  # noqa: BLE001 - only live quotes need this list
            log.warning("indmoney instruments: %s", type(e).__name__)
    conn.status, conn.last_sync, conn.message = "connected", utcnow(), f"{len(data['holdings'])} holdings, {new} new trades" + (f", {skipped} trades pehchane nahi gaye (tradebook import karein)" if skipped else "")
    db.commit()
    return dict(message=conn.message, positions=data["positions"], funds=data["funds"], us=data.get("us"))


def quote_broker(db, user_id) -> BrokerConn | None:
    q = select(BrokerConn).where(BrokerConn.user_id == user_id, BrokerConn.space == "real", BrokerConn.broker.in_(["zerodha", "indmoney"]), BrokerConn.status == "connected").order_by(BrokerConn.broker)
    return next((c for c in db.scalars(q) if decrypt(c.secret).get("quotes")), None)


def broker_quotes(db, user_id, symbols) -> dict:
    """Live prices from the user's own broker account: Kite (paid Connect plan) or INDmoney."""
    conn = quote_broker(db, user_id)
    if not conn:
        return {}
    from .market import live
    try:
        if conn.broker == "indmoney":
            return ind_quotes(db, conn, symbols)
        js = _get("https://api.kite.trade/quote", _kh(decrypt(conn.secret)), [("i", f"NSE:{s}") for s in symbols[:500]])["data"]
    except Exception as e:  # noqa: BLE001
        live.health.update(last_error=type(e).__name__, failures=live.health["failures"] + 1)
        return {}
    return {k.split(":")[1]: kite_quote(k.split(":")[1], q) for k, q in js.items()}


def kite_quote(s, q) -> dict:
    p, pc = q["last_price"], q["ohlc"]["close"]
    at = q.get("last_trade_time") or q["timestamp"]
    dp = q.get("depth") or {}
    return dict(symbol=s, price=p, prev_close=pc, open=q["ohlc"]["open"], high=q["ohlc"]["high"], low=q["ohlc"]["low"], volume=q.get("volume"), change=round(p - pc, 2), pct=round((p / pc - 1) * 100, 2) if pc else None,
                as_of=datetime.fromisoformat(at).replace(tzinfo=IST).isoformat(), kind="live", source="Zerodha Kite Connect", stale=False, depth=dp, upper_circuit=q.get("upper_circuit_limit"), lower_circuit=q.get("lower_circuit_limit"),
                bid=(dp.get("buy") or [{}])[0].get("price"), ask=(dp.get("sell") or [{}])[0].get("price"))
