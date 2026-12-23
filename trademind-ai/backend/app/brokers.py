"""Read-only broker connections. There is deliberately no order-placement function in this module or this app.

Endpoints checked against official docs on 23-Dec-2026: kite.trade/docs/connect/v3, upstox.com/developer, dhanhq.co/docs/v2.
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
from .models import BrokerConn, BrokerHolding, Trade
from .security import decrypt

log = logging.getLogger("trademind.broker")
CB = PUBLIC_URL + "/api/brokers/callback"
BROKERS = {
    "zerodha": dict(name="Zerodha (Kite Connect)", fields=["api_key", "api_secret"], login=True, quotes=True, docs="https://kite.trade/docs/connect/v3/",
                    cost="Personal plan free (portfolio, orders); Connect plan ₹500/month (live + historical data)", note="Access token roz subah expire hota hai: rozana ek baar login karna padta hai (exchange rule)."),
    "upstox": dict(name="Upstox", fields=["api_key", "api_secret"], login=True, quotes=False, docs="https://upstox.com/developer/api-documentation/", cost="Broker ki website par current pricing dekhein", note="Token roz expire hota hai."),
    "dhan": dict(name="Dhan", fields=["client_id", "access_token"], login=False, quotes=False, docs="https://dhanhq.co/docs/v2/", cost="Trading API free (DhanHQ site ke anusaar); Data API alag se paid", note="Access token Dhan web se generate karke yahan save karein."),
}
UNSUPPORTED = {"Angel One": "SmartAPI docs is environment se khul nahi paye, isliye integration verify nahi hua. CSV import use karein.", "Groww": "Groww Trade API paid subscription maangta hai. CSV/Excel import use karein."}


def _get(url, headers, params=None):
    r = httpx.get(url, headers=headers, params=params, timeout=20)
    if r.status_code in (401, 403):
        raise PermissionError("Broker session expire ho gaya ya permission nahi hai. Dobara login karein.")
    r.raise_for_status()
    return r.json()


def login_url(broker, cred, state):
    if broker == "zerodha":
        return f"https://kite.zerodha.com/connect/login?v=3&api_key={quote(cred['api_key'])}&redirect_params={quote(urlencode({'state': state}))}"
    if broker == "upstox":
        return "https://api.upstox.com/v2/login/authorization/dialog?" + urlencode(dict(response_type="code", client_id=cred["api_key"], redirect_uri=CB, state=state))
    raise ValueError("Is broker mein login redirect nahi hota")


def exchange(broker, cred, code) -> dict:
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
                    trades=[dict(symbol=x["tradingSymbol"], exchange=x["exchangeSegment"], side=x["transactionType"], qty=n(x["tradedQuantity"]), price=n(x["tradedPrice"]), id=str(x["exchangeTradeId"]), at=str(x["exchangeTime"])) for x in ts],
                    funds=dict(available=str(mg.get("availabelBalance")), used=str(mg.get("utilizedAmount")), cash=str(mg.get("sodLimit"))))
    raise ValueError("Unknown broker")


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
    have, new = set(db.scalars(select(Trade.dedupe).where(Trade.user_id == conn.user_id, Trade.space == conn.space))), 0
    for t in data["trades"]:
        if not str(t["exchange"]).upper().startswith(("NSE", "BSE")) or "FO" in str(t["exchange"]).upper():
            continue
        from .importers import day, tm
        d = day(t["at"]) or datetime.now(IST).date()
        sym, ex = rs(t["symbol"], None, d), "BSE" if str(t["exchange"]).upper().startswith("BSE") else "NSE"
        k = h("id", ex, d, sym, t["side"], t["id"])         # same key as a later tradebook import: no duplicates
        if k not in have:
            have.add(k)
            new += 1
            db.add(Trade(user_id=conn.user_id, space=conn.space, symbol=sym, exchange=ex, side=t["side"], qty=t["qty"], price=t["price"], date=d, time=tm(t["at"]), source=conn.broker, dedupe=k))
    conn.status, conn.last_sync, conn.message = "connected", utcnow(), f"{len(data['holdings'])} holdings, {new} new trades"
    db.commit()
    return dict(message=conn.message, positions=data["positions"], funds=data["funds"])


def quote_broker(db, user_id) -> BrokerConn | None:
    q = select(BrokerConn).where(BrokerConn.user_id == user_id, BrokerConn.space == "real", BrokerConn.broker == "zerodha", BrokerConn.status == "connected")
    c = db.scalar(q)
    return c if c and decrypt(c.secret).get("quotes") else None


def broker_quotes(db, user_id, symbols) -> dict:
    """Kite /quote (needs the paid Connect plan)."""
    conn = quote_broker(db, user_id)
    if not conn:
        return {}
    from .market import live
    try:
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
