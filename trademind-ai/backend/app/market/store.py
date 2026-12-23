"""Persistence and read access for market data, including split/bonus adjustment."""
import logging
import re
import threading
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func, select, text, update

from ..config import DATA_DIR, HISTORY_DAYS
from ..db import SessionLocal, engine, upsert, utcnow
from ..models import KV, CorpAction, IndexPrice, Instrument, MarketEvent, Price, SymbolChange
from . import nse
from .calendar import is_trading_day, now_ist

log = logging.getLogger("trademind.market")
FIELDS = ["open", "high", "low", "close", "volume", "turnover"]


# ---------- key/value ----------
def kv_get(db, key, default=None):
    row = db.get(KV, key)
    return row.value if row else default


def kv_set(db, key, value):
    row = db.get(KV, key)
    if row:
        row.value, row.updated_at = value, utcnow()
    else:
        db.add(KV(key=key, value=value))
    db.commit()


# ---------- ingest ----------
def _renamer(db):
    ch: dict[str, list] = {}
    for c in db.scalars(select(SymbolChange)):
        ch.setdefault(c.old, []).append((c.date, c.new))

    def ren(sym: str, d: date) -> str:
        for _ in range(6):
            nxt = [n for (cd, n) in ch.get(sym, []) if cd > d]
            if not nxt:
                break
            sym = nxt[0]
        return sym
    return ren


def refresh_masters(db):
    m = nse.masters()
    upsert(db, Instrument, m["instruments"], ["symbol"])
    known = {(c.old, c.new) for c in db.scalars(select(SymbolChange))}
    fresh = [c for c in m["changes"] if (c["old"], c["new"]) not in known]
    upsert(db, SymbolChange, fresh, ["old", "new"])
    if known:      # move history of newly renamed symbols
        for c in fresh:
            taken = select(Price.date).where(Price.symbol == c["new"])
            db.execute(update(Price).where(Price.symbol == c["old"], Price.date < c["date"], Price.date.not_in(taken))
                       .values(symbol=c["new"]).execution_options(synchronize_session=False))
    listed = {i["symbol"] for i in m["instruments"]}
    for ins in db.scalars(select(Instrument)):
        ins.active = ins.symbol in listed
    db.commit()


def ingest_day(db, d: date, ren) -> bool:
    bhav, idx = nse.day_files(d)
    if not bhav:
        return False
    rows = {}
    for r in nse.parse_bhav(bhav):
        if r["date"] != d:         # NSE sometimes serves the previous file: never relabel old prices
            return False
        r["symbol"] = ren(r["symbol"], d)
        rows[r["symbol"]] = r
    upsert(db, Price, list(rows.values()), ["symbol", "date"])
    if idx:
        upsert(db, IndexPrice, [r for r in nse.parse_indices(idx) if r["date"] == d], ["name", "date"])
    db.commit()
    return True


def ingest_pr(db, d: date, ren, latest=False) -> bool:
    raw = nse.pr_file(d)
    if not raw:
        return False
    pr = nse.parse_pr(raw)
    acts = {}
    for a in pr["actions"]:
        a["symbol"] = ren(a["symbol"], a["ex_date"])
        acts[(a["symbol"], a["ex_date"], a["purpose"])] = a
    upsert(db, CorpAction, list(acts.values()), ["symbol", "ex_date", "purpose"])
    if latest:
        have = {(e.symbol, e.date, e.title) for e in db.scalars(select(MarketEvent).where(MarketEvent.kind == "board"))}
        for m in pr["meetings"]:
            title = m["purpose"][:400]
            if (m["symbol"], m["date"], title) not in have:
                have.add((m["symbol"], m["date"], title))
                db.add(MarketEvent(symbol=m["symbol"], date=m["date"], kind="board", title=title, source="NSE PR file"))
        for ins in db.scalars(select(Instrument)):
            if ins.symbol in pr["mcap"]:
                ins.mcap = pr["mcap"][ins.symbol]
        kv_set(db, "bands", {"date": str(d), "hits": pr["bands"]})
    db.commit()
    return True


def last_date(db) -> date | None:
    return db.scalar(select(func.max(Price.date)))


def update_eod(progress=None, days: int | None = None) -> str:
    """Bring the local store up to date. Safe to re-run: it only fetches missing sessions."""
    with SessionLocal() as db:
        refresh_masters(db)
        ren = _renamer(db)
        now = now_ist()
        end = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
        start = end - timedelta(days=days or HISTORY_DAYS)
        have = set(db.scalars(select(Price.date).distinct()))
        absent = set(kv_get(db, "no_session", []))
        todo = [start + timedelta(i) for i in range((end - start).days + 1)]
        todo = [d for d in todo if d.weekday() < 5 and d not in have and str(d) not in absent and
                (d.year < 2026 or is_trading_day(d))]
        done, last_pr = 0, None
        for n, d in enumerate(todo):
            if ingest_day(db, d, ren):
                done += 1
                # The PR bundle lists ex-dates about two weeks ahead, so twice a week is enough for history.
                if last_pr is None or (d - last_pr).days >= 3 or (end - d).days < 5:
                    if ingest_pr(db, d, ren, latest=(end - d).days < 5):
                        last_pr = d
            elif (end - d).days > 5:
                absent.add(str(d))
            if progress and n % 10 == 0:
                progress(n + 1, len(todo), str(d))
        kv_set(db, "no_session", sorted(absent))
        ld = last_date(db)
    if done:
        clear_cache()
    return f"{done} new sessions; latest {ld}"


# ---------- adjustment ----------
def price_factors(dates: np.ndarray, opens: np.ndarray, closes: np.ndarray, actions: list[tuple[date, float]]):
    """Cumulative back-adjustment factor per row, plus the (ex_date, factor) pairs that were applied.

    An action is applied only when the ex-date gap in the raw prices agrees with it. That protects history from
    a mis-parsed or postponed action; a rejected action leaves prices untouched.
    """
    f = np.ones(len(dates))
    applied = []
    by_day: dict[date, float] = {}
    for ex, k in actions:
        if k and 0 < k < 1:
            by_day[ex] = by_day.get(ex, 1.0) * k
    for ex, k in sorted(by_day.items()):
        i = int(np.searchsorted(dates, np.datetime64(ex)))
        if i == 0 or i >= len(dates) or (dates[i] - np.datetime64(ex)).astype("timedelta64[D]").astype(int) > 7:
            continue
        gap = opens[i] / closes[i - 1]
        if abs(np.log(gap / k)) < min(0.25, abs(np.log(k)) * 0.6):
            f[:i] *= k
            applied.append((ex, k))
    return f, applied


def _actions(db, symbol=None):
    q = select(CorpAction.symbol, CorpAction.ex_date, CorpAction.factor).where(CorpAction.factor.is_not(None))
    if symbol:
        q = q.where(CorpAction.symbol == symbol)
    out: dict[str, list] = {}
    for s, ex, k in db.execute(q):
        out.setdefault(s, []).append((ex, k))
    return out


_cache: dict = {}
_lock = threading.RLock()


def clear_cache():
    with _lock:
        _cache.clear()


def cached(key, make):
    with _lock:
        if key not in _cache:
            if len(_cache) > 1200:        # drop per-stock frames, keep the expensive market-wide ones
                for k in [k for k in _cache if isinstance(k, tuple) and k[0] in ("raw", "adj")]:
                    del _cache[k]
            _cache[key] = make()
        return _cache[key]


def raw_history(db, symbol: str) -> pd.DataFrame:
    def make():
        q = select(Price.date, Price.open, Price.high, Price.low, Price.close, Price.volume, Price.turnover,
                   Price.deliv_pct).where(Price.symbol == symbol).order_by(Price.date)
        df = pd.DataFrame(db.execute(q).all(), columns=["date", *FIELDS, "deliv_pct"])
        df["date"] = pd.to_datetime(df["date"])
        return df.set_index("date")
    return cached(("raw", symbol), make)


def history(db, symbol: str) -> pd.DataFrame:
    """Split/bonus-adjusted daily candles. Empty frame when the symbol has no data."""
    def make():
        df = raw_history(db, symbol).copy()
        if df.empty:
            return df
        f, applied = price_factors(df.index.values.astype("datetime64[D]"), df.open.values, df.close.values,
                                   _actions(db, symbol).get(symbol, []))
        for c in ("open", "high", "low", "close"):
            df[c] = df[c] * f
        df["volume"] = df["volume"] / f
        df.attrs["splits"] = [(str(a), b) for a, b in applied]
        return df
    return cached(("adj", symbol), make)


def index_history(db, name="NIFTY 50") -> pd.DataFrame:
    def make():
        q = select(IndexPrice.date, IndexPrice.open, IndexPrice.high, IndexPrice.low, IndexPrice.close,
                   IndexPrice.volume, IndexPrice.pe, IndexPrice.pb, IndexPrice.div_yield
                   ).where(IndexPrice.name == name.upper()).order_by(IndexPrice.date)
        df = pd.DataFrame(db.execute(q).all(), columns=["date", "open", "high", "low", "close", "volume", "pe", "pb", "dy"])
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date").astype(float)
        for c in ("open", "high", "low"):
            df[c] = df[c].fillna(df["close"])
        return df
    return cached(("idx", name.upper()), make)


def panel(db) -> dict[str, pd.DataFrame]:
    """Whole-market adjusted matrices (date x symbol), including companies that have since been delisted."""
    def make():
        ld = last_date(db)
        n = db.scalar(select(func.count()).select_from(CorpAction))
        cnt = db.scalar(select(func.count(Price.date.distinct())))
        path = DATA_DIR / f"panel-{ld}-{cnt}-{n}.npz"
        if path.exists():
            z = np.load(path, allow_pickle=False)
            ix, cols = pd.DatetimeIndex(z["dates"]), z["cols"].astype(str)
            return {k: pd.DataFrame(z[k], index=ix, columns=cols) for k in FIELDS}
        db.rollback()
        df = pd.read_sql(text("select symbol,date,open,high,low,close,volume,turnover from prices"), engine,
                         parse_dates=["date"])
        out = {k: df.pivot(index="date", columns="symbol", values=k).astype("float32") for k in FIELDS}
        days = out["close"].index.values.astype("datetime64[D]")
        for s, acts in _actions(db).items():
            if s not in out["close"]:
                continue
            c = out["close"][s].values
            ok = ~np.isnan(c)
            if ok.sum() < 2:
                continue
            f, applied = price_factors(days[ok], out["open"][s].values[ok], c[ok], acts)
            if applied:
                full = pd.Series(np.nan, index=out["close"].index)
                full[ok] = f
                full = full.bfill().fillna(1.0).astype("float32")
                for k in ("open", "high", "low", "close"):
                    out[k][s] = out[k][s] * full
                out["volume"][s] = out["volume"][s] / full
        for old in DATA_DIR.glob("panel-*.npz"):
            old.unlink()
        np.savez(path, dates=out["close"].index.values, cols=np.array(out["close"].columns, dtype="U40"),
                 **{k: v.values for k, v in out.items()})
        return out
    return cached("panel", make)


# ---------- quotes ----------
def eod_quotes(db, symbols=None) -> dict[str, dict]:
    ld = last_date(db)
    if not ld:
        return {}
    q = select(Price).where(Price.date == ld)
    if symbols is not None:
        q = q.where(Price.symbol.in_(list(symbols)))
    out = {p.symbol: _quote(p) for p in db.scalars(q)}
    for s in set(symbols or []) - set(out):       # not traded in the latest session: say how old the price is
        p = db.scalar(select(Price).where(Price.symbol == s).order_by(Price.date.desc()).limit(1))
        if p:
            out[s] = _quote(p) | {"stale": True}
    # On an ex-split/bonus day the raw previous close is not comparable: adjust it.
    today: dict[str, float] = {}
    for a in db.scalars(select(CorpAction).where(CorpAction.ex_date == ld, CorpAction.factor.is_not(None))):
        today[a.symbol] = today.get(a.symbol, 1.0) * a.factor
    for s, k in today.items():
        r = out.get(s)
        if r and r["prev_close"] and abs(np.log(r["open"] / r["prev_close"] / k)) < 0.25:
            r["prev_close"] = round(r["prev_close"] * k, 2)
            r["change"] = round(r["price"] - r["prev_close"], 2)
            r["pct"] = round((r["price"] / r["prev_close"] - 1) * 100, 2)
    return out


def _quote(p: Price) -> dict:
    pc = p.prev_close
    return dict(symbol=p.symbol, price=p.close, prev_close=pc, open=p.open, high=p.high, low=p.low, volume=p.volume,
                turnover=p.turnover, deliv_pct=p.deliv_pct, change=round(p.close - pc, 2) if pc else None,
                pct=round((p.close / pc - 1) * 100, 2) if pc else None, as_of=f"{p.date}T15:30:00+05:30",
                kind="eod", source="NSE EOD bhavcopy", stale=False)


def one_dividend_each(rows) -> list:
    """NSE republishes the same dividend with new wording. One entry per type; a repeat of the same amount is a duplicate.

    Different amounts of the same type on one ex-date are a revised announcement: the larger is kept.
    Different types with different amounts (final + special) are both real.
    """
    out: dict[tuple, dict] = {}
    for a in rows:
        k = re.split(r"\s*-\s*R[SE]|\s+R[SE]\b", a.purpose.upper().replace("AGM/", ""), maxsplit=1)[0].strip()
        g = out.setdefault((a.symbol, a.ex_date), {})
        same = next((t for t, x in g.items() if a.amount and x.amount == a.amount), None)
        if same is None and (k not in g or (a.amount or 0) > (g[k].amount or 0)):
            g[k] = a
    return [a for g in out.values() for a in g.values()]


def dividends(db, *where) -> list:
    return one_dividend_each(db.scalars(select(CorpAction).where(CorpAction.kind == "dividend", *where).order_by(CorpAction.ex_date, CorpAction.symbol, CorpAction.purpose)))
