"""Nightly market-wide snapshot: features for the screener, heatmap and opportunity scanner."""
import math
import os
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context
from types import SimpleNamespace

import numpy as np
import pandas as pd
from sqlalchemy import delete, select

from ..db import SessionLocal, upsert
from ..market import store
from ..models import CorpAction, Fundamental, Instrument, News, Snapshot
from . import fundamentals as F
from . import indicators as I
from . import patterns as P
from . import technical as T

r = lambda x, n=2: None if x is None or not np.isfinite(x) else round(float(x), n)  # noqa: E731


def snapshot_all() -> str:
    with SessionLocal() as db:
        pn = store.panel(db)
        ld = pn["close"].index[-1]
        bench = store.index_history(db).close
        recent = pn["close"].iloc[-1].notna()
        ins = {i.symbol: i for i in db.scalars(select(Instrument))}
        syms = [s for s in pn["close"].columns if recent[s] and s in ins]
        splits: dict[str, list] = {}         # a dividend paid before a split must be restated per new share
        for a in db.scalars(select(CorpAction).where(CorpAction.factor.is_not(None), CorpAction.ex_date > (ld - pd.Timedelta(days=365)).date(), CorpAction.ex_date <= ld.date())):
            splits.setdefault(a.symbol, []).append((a.ex_date, a.factor))
        divs: dict[str, float] = {}
        for a in store.dividends(db, CorpAction.ex_date > (ld - pd.Timedelta(days=365)).date(), CorpAction.ex_date <= ld.date()):
            divs[a.symbol] = divs.get(a.symbol, 0) + (a.amount or 0) * math.prod(f for d, f in splits.get(a.symbol, []) if d > a.ex_date)
        funda = set(db.scalars(select(Fundamental.symbol).distinct()))
        news: dict[str, dict] = {}
        for n in db.scalars(select(News).where(News.symbol.is_not(None), News.importance >= 2, News.published_at > ld - pd.Timedelta(days=15)).order_by(News.published_at.desc())):
            news.setdefault(n.symbol, {}).setdefault(n.sentiment, n.headline[:200])
        # equal-weight industry returns for the sector comparison
        c = pn["close"]
        r250 = (c.iloc[-1] / c.iloc[-250] - 1) * 100 if len(c) > 250 else c.iloc[-1] * np.nan
        ind_ret: dict[str, list] = {}
        for s in syms:
            if ins[s].industry and np.isfinite(r250[s]):
                ind_ret.setdefault(ins[s].industry, []).append(float(r250[s]))
        ind_med = {k: float(np.median(v)) for k, v in ind_ret.items() if len(v) >= 5}
        todo = []
        for s in syms:
            df = pd.DataFrame({k: pn[k][s] for k in store.FIELDS}).dropna(subset=["close"]).tail(760).astype(float)
            if len(df) >= 60:
                i = ins[s]
                card = SimpleNamespace(name=i.name, industry=i.industry, mcap=i.mcap, nifty500=i.nifty500)
                todo.append((s, df, card, divs.get(s, 0), news.get(s, {}), ind_med.get(i.industry), _fund(db, s, i, float(df.close.iloc[-1])) if s in funda else None))
        rows = [dict(symbol=s, date=ld.date(), data=d) for s, d in _map(todo, bench)]
        db.execute(delete(Snapshot))
        upsert(db, Snapshot, rows, ["symbol"])
        db.commit()
        store.clear_cache()
    return f"{len(rows)} stocks analysed for {ld.date()}"


def _chunk(a):
    items, bench = a
    return [(x[0], one(x[0], x[1], bench, *x[2:])) for x in items]


def _map(todo, bench):
    """Spread the work over CPU cores; if worker processes are not possible, do it here."""
    n = min(4, max(1, (os.cpu_count() or 1) - 1))
    parts = [(todo[i:i + 60], bench) for i in range(0, len(todo), 60)]
    if n > 1 and len(todo) > 200:
        try:
            with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as ex:
                return [y for p in ex.map(_chunk, parts) for y in p]
        except (BrokenProcessPool, OSError):
            pass
    return [y for p in parts for y in _chunk(p)]


def _fund(db, s, ins, price):
    a, q, p, _ = F.load(db, s)
    return F.metrics(ins, a, q, p, price)


def one(sym, df, bench, ins, div, news, ind_ret, m) -> dict:
    c = df.close
    px, n = float(c.iloc[-1]), len(df)
    ret = lambda k: r((px / c.iloc[-k - 1] - 1) * 100) if n > k else None  # noqa: E731
    e = {k: r(I.ema(c, k).iloc[-1]) for k in (20, 50, 200)}
    a, pdi, ndi = (r(x.iloc[-1], 1) for x in I.adx(df))
    at = r(I.atr(df).iloc[-1])
    hi, lo = float(df.high.tail(250).max()), float(df.low.tail(250).min())
    va = df.volume.tail(21).iloc[:-1].mean()
    b = bench.reindex(df.index).ffill()
    rs = r(((px / c.iloc[-64]) / (b.iloc[-1] / b.iloc[-64]) - 1) * 100) if n > 64 else None
    h = I.macd(c)[2]
    ub, mb, lb = (x.iloc[-1] for x in I.bollinger(c))
    zones = I.support_resistance(df)
    sup = next((z for z in zones[::-1] if z["price"] < px), None)
    res = next((z for z in zones if z["price"] > px), None)
    pr = F.price_risk(df, bench)
    st = F.sector_type(ins.industry, ins.name)
    rc = F.risk_class(pr, m, st)
    ev = T.events(df)
    summ = T.score(T.signals(df, bench))
    stv = I.supertrend(df)[1].iloc[-1]
    d = dict(name=ins.name, industry=ins.industry, mcap_cr=r(ins.mcap / 1e7, 0) if ins.mcap else None, n500=ins.nifty500, price=r(px), day=ret(1), w1=ret(5), m1=ret(21), m3=ret(63), m6=ret(126), y1=ret(249),
             rsi=r(I.rsi(c).iloc[-1], 1), ema20=e[20], ema50=e[50], ema200=e[200], adx=a, di_plus=pdi, di_minus=ndi, atr=at, atr_pct=r(at / px * 100) if at else None, macd_hist=r(h.iloc[-1], 3), macd_up=bool(h.iloc[-1] > h.iloc[-2]) if n > 40 else None,
             supertrend=int(stv), bb_pos=r((px - lb) / (ub - lb)) if ub > lb else None, high52=r(hi), low52=r(lo), from_high=r((px / hi - 1) * 100), above_low=r((px / lo - 1) * 100), vol_ratio=r(df.volume.iloc[-1] / va) if va else None,
             turnover_cr=r(pr["turnover_cr"]), volatility=r(pr["vol"], 1), beta=r(pr["beta"]), max_dd=r(pr["max_dd"], 1), rs63=rs, div_yield=r(div / px * 100) if div else None, risk=rc["category"], risk_score=rc["score"], risk_cov=rc["coverage"],
             tech=summ["score"], tech_label=summ["label"], events=ev, support=sup, resistance=res, patterns=[p["key"] for p in P.last_patterns(df)], sector_y1=r(ind_ret) if ind_ret is not None else None,
             news_pos=news.get("positive"), news_neg=news.get("negative"), spark=[r(x) for x in c.tail(30)], bars=n)
    if m:
        d |= {k: r(m.get(k)) for k in ("pe", "pb", "roe", "roce", "debt_equity", "profit_cagr", "revenue_cagr", "profit_yoy_q", "op_margin", "fcf_yield", "pledge_pct")}
        s = [x["score"] for x in F.assess(m | {"turnover_cr": pr["turnover_cr"]}, st).values() if x["score"] is not None]
        d["quality"] = round(sum(s) / len(s)) if s else None
        d["value_verdict"] = F.real_value(df, m, st, ind_ret)["verdict"]
    return d


ok = lambda v, f: v is not None and f(v)  # noqa: E731
CATS = {
    "breakout": ("Potential breakouts", lambda d: any(e["kind"] == "breakout" for e in d["events"])),
    "rel_strength": ("High relative strength", lambda d: ok(d["rs63"], lambda v: v > 15) and ok(d["ema200"], lambda v: d["price"] > v)),
    "volume": ("Unusual volume", lambda d: ok(d["vol_ratio"], lambda v: v > 3)),
    "near_support": ("Near support", lambda d: d["support"] and d["support"]["distance_pct"] > -3 and ok(d["ema200"], lambda v: d["price"] > v)),
    "near_resistance": ("Near resistance", lambda d: d["resistance"] and d["resistance"]["distance_pct"] < 3),
    "reversal": ("Potential trend reversal", lambda d: any(e["kind"] == "divergence" for e in d["events"]) or bool(set(d["patterns"]) & {"morning_star", "evening_star", "bullish_engulfing", "bearish_engulfing"})),
    "oversold": ("Oversold", lambda d: ok(d["rsi"], lambda v: v < 30)), "overbought": ("Overbought", lambda d: ok(d["rsi"], lambda v: v > 70)),
    "dividend": ("Dividend yield", lambda d: ok(d["div_yield"], lambda v: 3 < v < 12)),
    "pos_news": ("Positive announcements", lambda d: bool(d["news_pos"])), "neg_news": ("Negative announcements", lambda d: bool(d["news_neg"])),
    "risky": ("Risky stocks", lambda d: d["risk"] in ("High risk", "Very high risk")), "high_vol": ("High volatility", lambda d: ok(d["volatility"], lambda v: v > 50)),
    "quality": ("Strong fundamentals", lambda d: ok(d.get("quality"), lambda v: v >= 65)), "growth": ("Earnings growth", lambda d: ok(d.get("profit_cagr"), lambda v: v > 15) and ok(d.get("profit_yoy_q"), lambda v: v > 10)),
    "low_debt": ("Low debt", lambda d: ok(d.get("debt_equity"), lambda v: v < .3)), "undervalued": ("Potential undervaluation", lambda d: d.get("value_verdict") == "Potential undervaluation"),
    "value_trap": ("Value traps", lambda d: d.get("value_verdict") in ("Value trap", "Structural business decline")),
}
NEEDS_FUND = {"quality", "growth", "low_debt", "undervalued", "value_trap"}


def research(sym, d, as_of, held=False) -> dict:
    """An explained research card. `evidence_score` is the share of listed checks that pass: agreement, not probability."""
    px, a = d["price"], d["atr"] or 0
    checks = [
        ("Price 200 EMA ke upar", None if d["ema200"] is None else px > d["ema200"]), ("20 EMA > 50 EMA", None if not d["ema50"] else d["ema20"] > d["ema50"]),
        ("Trend majboot (ADX>20, +DI>-DI)", None if d["adx"] is None else d["adx"] > 20 and d["di_plus"] > d["di_minus"]), ("Supertrend green", d["supertrend"] > 0),
        ("NIFTY se behtar (3 mahine)", None if d["rs63"] is None else d["rs63"] > 0), ("MACD momentum positive", None if d["macd_hist"] is None else d["macd_hist"] > 0),
        ("RSI 40–70 ke beech (overheated nahi)", None if d["rsi"] is None else 40 <= d["rsi"] <= 70), ("Volume average se zyada", None if d["vol_ratio"] is None else d["vol_ratio"] > 1),
        ("Risk category High nahi", None if d["risk_score"] is None else d["risk"] not in ("High risk", "Very high risk")), ("Koi negative official news nahi", not d["news_neg"]),
        ("Fundamental quality 50+", None if d.get("quality") is None else d["quality"] >= 50)]
    have = [(t, v) for t, v in checks if v is not None]
    pos, neg = [t for t, v in have if v], [t for t, v in have if not v]
    sc = round(len(pos) / len(have) * 100) if have else None
    ill = (d["turnover_cr"] or 0) < 1
    bear = sc is not None and sc <= 30 and ok(d["ema200"], lambda v: px < v)
    if d["bars"] < 200 or sc is None:
        lab = "Insufficient information"
    elif d["risk"] == "Very high risk" or ill:
        lab = "Avoid due to risk"
    elif held and (sc < 40 or d["news_neg"]):
        lab = "Review existing position"
    elif bear:
        lab = "Potential bearish setup"
    elif sc >= 75 and any(e["confirmed"] and e["bias"] == "bullish" for e in d["events"]):
        lab = "Potential bullish setup"
    elif sc >= 60:
        lab = "Wait for confirmation"
    else:
        lab = "Watch"
    plan = None
    if a and lab in ("Potential bullish setup", "Wait for confirmation", "Watch") and px > a * 3:
        stop = px - 2 * a
        if d["support"] and stop < d["support"]["low"] < px - .5 * a:
            stop = d["support"]["low"] - .25 * a
        t1, t2 = px + 2 * (px - stop), px + 3 * (px - stop)
        plan = dict(entry_low=r(px - .3 * a), entry_high=r(px + .3 * a), stop=r(stop), target1=r(t1), target2=r(t2), rr=2.0, risk_pct=r((px - stop) / px * 100),
                    obstacle=d["resistance"]["price"] if d["resistance"] and d["resistance"]["price"] < t1 else None)
    trend = "Uptrend" if ok(d["ema200"], lambda v: px > v) and d["ema20"] > d["ema50"] else "Downtrend" if ok(d["ema200"], lambda v: px < v) and d["ema20"] < d["ema50"] else "Mixed / sideways"
    lvl = d["resistance"]["price"] if d["resistance"] else d["high52"]
    return dict(symbol=sym, name=d["name"], industry=d["industry"], price=px, day=d["day"], as_of=str(as_of), trend=trend, horizon="Swing / positional (2–12 hafte), daily data par", label=lab, evidence_score=sc, checks=f"{len(pos)}/{len(have)} checks",
                setup=[e["text"] for e in d["events"]] or ["Aaj koi khaas breakout, gap ya pattern nahi."], fundamental=f"Quality score {d['quality']}/100" if d.get("quality") is not None else "Fundamental data available nahi",
                news=d["news_neg"] or d["news_pos"] or "15 din mein koi badi official khabar nahi", risk=d["risk"], supporting=pos, negative=neg + ([d["news_neg"]] if d["news_neg"] else []), missing=[t for t, v in checks if v is None],
                confirm=f"₹{lvl} ke upar 1.5x volume ke saath close, aur NIFTY bhi 50 EMA ke upar." if lvl else "Volume ke saath trend direction mein close.", invalidate=f"₹{plan['stop']} ke neeche daily close." if plan else "Trend palatne par.", plan=plan, spark=d["spark"], turnover_cr=d["turnover_cr"])


def snapshots(db, **_):
    return store.cached("snaps", lambda: {s.symbol: (s.date, s.data) for s in db.scalars(select(Snapshot))})


def breadth(db) -> dict:
    pn = store.panel(db)
    c = pn["close"]
    a, b = c.iloc[-1], c.iloc[-2]
    ch = ((a / b - 1) * 100).dropna()
    liq = pn["turnover"].iloc[-1] > 1e6
    ch = ch[liq.reindex(ch.index)]
    e200 = [d for _, (_, d) in snapshots(db).items() if d["ema200"]]
    pc = c.pct_change(fill_method=None).tail(60)
    return dict(advances=int((ch > 0).sum()), declines=int((ch < 0).sum()), unchanged=int((ch == 0).sum()), ratio=r((ch > 0).sum() / max((ch < 0).sum(), 1)), above200=r(sum(d["price"] > d["ema200"] for d in e200) / len(e200) * 100, 1) if e200 else None,
                new_highs=sum(ok(d["from_high"], lambda v: v > -.5) for _, d in snapshots(db).values()), new_lows=sum(ok(d["above_low"], lambda v: v < .5) for _, d in snapshots(db).values()),
                history=[dict(d=str(i.date()), a=int((x > 0).sum()), x=int((x < 0).sum())) for i, x in pc.iterrows()])
