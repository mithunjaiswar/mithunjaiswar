"""Quote providers. Priority: connected broker (licensed to the user) > opt-in delayed feed > NSE end-of-day."""
import time
from datetime import datetime

import httpx
from sqlalchemy import select

from ..config import IST
from ..models import Setting
from . import store
from .calendar import now_ist, status

YH = "https://query1.finance.yahoo.com"
UA = {"User-Agent": "Mozilla/5.0"}
_quotes: dict[str, tuple[float, dict]] = {}
health = {"provider": "NSE EOD", "last_ok": None, "last_error": None, "failures": 0}


def yahoo_enabled(db, user_id=None) -> bool:
    """Off unless the user switched it on: Yahoo's feed is unofficial, delayed, and personal-use only."""
    q = select(Setting).where(Setting.key == "providers", Setting.space == "real")
    if user_id:
        q = q.where(Setting.user_id == user_id)
    return any(s.value.get("yahoo") for s in db.scalars(q))


def yahoo_chart(symbol: str, interval="5m", rng="5d") -> list[dict]:
    r = httpx.get(f"{YH}/v8/finance/chart/{symbol}", params={"interval": interval, "range": rng}, headers=UA, timeout=12)
    r.raise_for_status()
    return parse_yahoo_chart(r.json())


def parse_yahoo_chart(js: dict) -> list[dict]:
    res = js["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(res.get("timestamp") or []):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):          # a missing bar stays missing
            continue
        out.append(dict(time=t, open=o, high=h, low=l, close=c, volume=q["volume"][i] or 0))
    return out


def yahoo_quote(symbol: str) -> dict:
    r = httpx.get(f"{YH}/v8/finance/chart/{symbol}.NS", params={"interval": "1m", "range": "1d"}, headers=UA, timeout=8)
    r.raise_for_status()
    m = r.json()["chart"]["result"][0]["meta"]
    p, pc = m["regularMarketPrice"], m.get("previousClose") or m.get("chartPreviousClose")
    return dict(symbol=symbol, price=round(p, 2), prev_close=pc, high=m.get("regularMarketDayHigh"),
                low=m.get("regularMarketDayLow"), volume=m.get("regularMarketVolume"), open=None,
                change=round(p - pc, 2) if pc else None, pct=round((p / pc - 1) * 100, 2) if pc else None,
                as_of=datetime.fromtimestamp(m["regularMarketTime"], IST).isoformat(), kind="delayed",
                source="Yahoo Finance (unofficial, delayed)", stale=False)


def quotes(db, symbols: list[str], user_id=None) -> dict[str, dict]:
    """Best available quote per symbol. Every quote carries its own kind, source and timestamp."""
    symbols = list(dict.fromkeys(symbols))
    out = store.eod_quotes(db, symbols)
    if not status()["open"]:
        return out
    from .. import brokers
    fresh = brokers.broker_quotes(db, user_id, symbols) if user_id else {}
    if fresh:
        health.update(provider=next(iter(fresh.values()))["source"], last_ok=now_ist().isoformat(), last_error=None, failures=0)
    elif yahoo_enabled(db, user_id):
        now = time.time()
        for s in symbols[:40]:
            if s in _quotes and now - _quotes[s][0] < 60:
                fresh[s] = _quotes[s][1]
                continue
            try:
                fresh[s] = yahoo_quote(s)
                _quotes[s] = (now, fresh[s])
                health.update(provider="Yahoo (delayed)", last_ok=now_ist().isoformat(), last_error=None, failures=0)
            except Exception as e:  # noqa: BLE001 - feed failure must degrade to EOD, never break the page
                health["failures"] += 1
                health["last_error"] = type(e).__name__
                if health["failures"] > 3:
                    break
    for s, q in fresh.items():
        age = (now_ist() - datetime.fromisoformat(q["as_of"])).total_seconds()
        q["stale"] = age > 1200
        out[s] = q
    return out


def feed_status(db, user_id=None) -> dict:
    """What the header badge shows. `realtime_signals` gates every time-sensitive intraday signal."""
    st, ld = status(), store.last_date(db)
    from .. import brokers
    if user_id and brokers.quote_broker(db, user_id):
        kind = "live" if health["last_ok"] and not health["last_error"] else "live-unverified"
    elif yahoo_enabled(db, user_id):
        kind = "delayed"
    else:
        kind = "eod"
    from datetime import timedelta
    expected = now_ist().date()
    if now_ist().hour < 19 or st["state"] in ("holiday",) or expected.weekday() > 4:
        expected -= timedelta(days=1)
    from .calendar import is_trading_day
    while not is_trading_day(expected):
        expected -= timedelta(days=1)
    return dict(market=st, kind=kind, last_eod=str(ld) if ld else None, expected_eod=str(expected),
                eod_stale=bool(ld and ld < expected), no_data=ld is None, provider=health["provider"] if kind != "eod" else "NSE EOD files",
                health=health, realtime_signals=kind == "live" and st["open"])
