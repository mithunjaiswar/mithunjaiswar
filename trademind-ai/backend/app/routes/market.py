from datetime import date, timedelta

import numpy as np
import pandas as pd
from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, or_, select

from .. import brokers, importers
from ..db import upsert
from ..engines import fundamentals as F
from ..engines import indicators as I
from ..engines import patterns, scanner, technical
from ..engines.strategies import IND
from ..market import live, news as N, store
from ..market.calendar import HOLIDAYS, MPC, now_ist
from ..models import BrokerHolding, CorpAction, Fundamental, IndexPrice, Instrument, MarketEvent, News, Trade, Watch
from ..security import Ctx, current, throttle

r = APIRouter(prefix="/api")
NONE = lambda x, n=2: None if x is None or pd.isna(x) or not np.isfinite(x) else round(float(x), n)  # noqa: E731
SECTORS = ["NIFTY BANK", "NIFTY IT", "NIFTY AUTO", "NIFTY PHARMA", "NIFTY FMCG", "NIFTY METAL", "NIFTY REALTY", "NIFTY ENERGY", "NIFTY MEDIA", "NIFTY PSU BANK", "NIFTY FINANCIAL SERVICES", "NIFTY HEALTHCARE INDEX", "NIFTY CONSUMER DURABLES", "NIFTY OIL & GAS"]
MAIN = ["NIFTY 50", "SENSEX", "NIFTY BANK", "NIFTY NEXT 50", "NIFTY MIDCAP 100", "NIFTY SMALLCAP 100", "NIFTY 500", "INDIA VIX"]


def ins_or_404(db, s) -> Instrument:
    s = s.upper()
    i = db.get(Instrument, s)
    if not i:
        raise HTTPException(404, f"{s} NSE list mein nahi mila")
    return i


@r.get("/status")
def status_(c: Ctx = Depends(current)):
    return live.feed_status(c.db, c.user.id)


@r.get("/search")
def search(q: str, c: Ctx = Depends(current)):
    q = q.strip().upper()
    if not q:
        return []
    rows = c.db.scalars(select(Instrument).where(Instrument.active, or_(Instrument.symbol.contains(q, autoescape=True), func.upper(Instrument.name).contains(q, autoescape=True))).limit(300))
    return [dict(symbol=i.symbol, name=i.name, industry=i.industry) for i in sorted(rows, key=lambda i: (i.symbol != q, not i.symbol.startswith(q), -(i.mcap or 0)))[:12]]


def idx_card(db, n, spark=30):
    h = store.index_history(db, n)
    if len(h) < 2:
        return None
    c = h.close
    p = lambda k: NONE((c.iloc[-1] / c.iloc[-k - 1] - 1) * 100) if len(c) > k else None  # noqa: E731
    return dict(name=n, close=NONE(c.iloc[-1]), change=NONE(c.iloc[-1] - c.iloc[-2]), day=p(1), w1=p(5), m1=p(21), m3=p(63), y1=p(249), high=NONE(h.high.iloc[-1]), low=NONE(h.low.iloc[-1]), pe=NONE(h.pe.iloc[-1]), pb=NONE(h.pb.iloc[-1]), dy=NONE(h.dy.iloc[-1]), date=str(h.index[-1].date()), spark=[NONE(x) for x in c.tail(spark)])


@r.get("/market/overview")
def overview(c: Ctx = Depends(current)):
    db = c.db
    if not store.last_date(db):
        return dict(empty=True, feed=live.feed_status(db, c.user.id))
    sn = scanner.snapshots(db)
    big = [(s, d) for s, (_, d) in sn.items() if d["n500"] and d["day"] is not None]
    row = lambda s, d: dict(symbol=s, name=d["name"], price=d["price"], day=d["day"], turnover_cr=d["turnover_cr"], vol_ratio=d["vol_ratio"], spark=d["spark"])  # noqa: E731
    bands = store.kv_get(db, "bands", {}) or {}
    return dict(empty=False, feed=live.feed_status(db, c.user.id), indices=[x for n in MAIN if (x := idx_card(db, n))], sectors=[x for n in SECTORS if (x := idx_card(db, n))], breadth=scanner.breadth(db), universe="NIFTY 500",
                gainers=[row(*x) for x in sorted(big, key=lambda x: -x[1]["day"])[:8]], losers=[row(*x) for x in sorted(big, key=lambda x: x[1]["day"])[:8]], active=[row(*x) for x in sorted(big, key=lambda x: -(x[1]["vol_ratio"] or 0))[:8]],
                circuits=dict(date=bands.get("date"), upper=sum(v == "H" for v in bands.get("hits", {}).values()), lower=sum(v == "L" for v in bands.get("hits", {}).values())), sensex=None if db.scalar(select(IndexPrice.name).where(IndexPrice.name == "SENSEX").limit(1)) else "SENSEX ka data BSE ki official file se market data update ke saath aayega.")


@r.get("/market/heatmap")
def heatmap(c: Ctx = Depends(current)):
    return [dict(symbol=s, name=d["name"], industry=d["industry"] or "Other", mcap=d["mcap_cr"], day=d["day"], w1=d["w1"], m1=d["m1"], y1=d["y1"], price=d["price"]) for s, (_, d) in scanner.snapshots(c.db).items() if d["n500"] and d["mcap_cr"]]


@r.get("/quotes")
def quotes(symbols: str, c: Ctx = Depends(current)):
    return live.quotes(c.db, [s for s in symbols.upper().split(",") if s][:200], c.user.id)


@r.get("/candles/{symbol:path}")
def candles(symbol: str, tf: str = "1d", ha: bool = False, ind: str = "", c: Ctx = Depends(current)):
    """Candles plus indicator overlays. Intraday comes only from a broker or the opt-in delayed feed."""
    db, symbol = c.db, symbol.upper()
    INTRA = {"1m": ("1m", "5d"), "3m": ("1m", "5d"), "5m": ("5m", "1mo"), "15m": ("15m", "1mo"), "30m": ("30m", "1mo"), "1h": ("60m", "3mo"), "4h": ("60m", "6mo")}
    is_idx = db.scalar(select(IndexPrice.name).where(IndexPrice.name == symbol).limit(1)) is not None
    src, kind = "NSE EOD files (split/bonus adjusted)", "eod"
    if tf in INTRA:
        qb = brokers.quote_broker(db, c.user.id)
        own = bool(qb and qb.broker == "indmoney" and not is_idx)
        if is_idx or not (own or live.yahoo_enabled(db, c.user.id)):
            raise HTTPException(409, "Intraday candles ke liye live/delayed data source chahiye. Settings → Data sources mein on karein, ya broker ka paid data plan connect karein.")
        ins_or_404(db, symbol)
        try:
            rows = brokers.ind_candles(db, c.user.id, symbol, {"1h": 60, "4h": 60}.get(tf) or int(INTRA[tf][0][:-1]), {"1mo": 28, "3mo": 56, "6mo": 84}.get(INTRA[tf][1], 7)) if own else []
            own = bool(rows)
            if not rows and live.yahoo_enabled(db, c.user.id):
                rows = live.yahoo_chart(symbol + ".NS", *INTRA[tf])
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, "Delayed data provider abhi jawab nahi de raha. Thodi der baad try karein.") from e
        df = pd.DataFrame(rows)
        if df.empty:
            raise HTTPException(404, "Intraday data nahi mila")
        df.index = pd.to_datetime(df.pop("time") + 19800, unit="s")        # chart axis in IST
        if tf in ("3m", "4h"):
            df = I.resample(df, "3min" if tf == "3m" else "4h")
        src, kind = ("INDmoney", "live") if own else ("Yahoo Finance (unofficial, delayed)", "delayed")
    elif tf in ("1d", "1w", "1M"):
        df = store.index_history(db, symbol) if is_idx else store.history(db, ins_or_404(db, symbol).symbol)
        if df.empty:
            raise HTTPException(404, "Is symbol ka price data nahi hai")
        if tf != "1d":
            df = I.resample(df, tf)
    else:
        raise HTTPException(422, "Unknown timeframe")
    out = I.heikin_ashi(df) if ha else df
    t = (lambda x: int(x.timestamp())) if tf in INTRA else (lambda x: str(x.date()))
    ts = [t(x) for x in df.index]
    lines = {}

    def put(k, s):
        lines[k] = [dict(time=a, value=round(float(v), 4)) for a, v in zip(ts, s) if pd.notna(v)]
    for k in [x for x in ind.split(",") if x][:12]:
        nm, _, a = k.partition(":")
        n = int(a) if a.isdigit() and 1 <= int(a) <= 400 else None
        if nm in ("ema", "sma"):
            put(k, getattr(I, nm)(df.close, n or 20))
        elif nm == "vwap":
            put(k, I.session_vwap(df) if tf in INTRA else I.vwap(df, n or 20))
        elif nm == "bb":
            for x, s in zip(("upper", "mid", "lower"), I.bollinger(df.close)):
                put(f"bb_{x}", s)
        elif nm == "st":
            put("st", I.supertrend(df)[0])
        elif nm == "ichi":
            for x, s in I.ichimoku(df).items():
                put(f"ichi_{x}", s)
        elif nm == "rsi":
            put("rsi", I.rsi(df.close))
        elif nm == "macd":
            for x, s in zip(("macd", "macd_signal", "macd_hist"), I.macd(df.close)):
                put(x, s)
        elif nm == "adx":
            put("adx", I.adx(df)[0])
        elif nm == "atr":
            put("atr", I.atr(df))
        elif nm == "obv":
            put("obv", I.obv(df))
        elif nm == "stoch":
            for x, s in zip(("stoch_k", "stoch_d"), I.stoch_rsi(df.close)):
                put(x, s)
    pats = []
    if len(df) > 20:
        for k, m in patterns.on_frame(df).items():
            pats += [dict(time=ts[i], key=k, name=patterns.META[k][0], bias=patterns.META[k][1]) for i in np.flatnonzero(m) if i > len(df) - 400]
    return dict(symbol=symbol, tf=tf, source=src, kind=kind, last=ts[-1], index=is_idx, candles=[dict(time=a, open=NONE(x.open), high=NONE(x.high), low=NONE(x.low), close=NONE(x.close), volume=float(x.volume) if pd.notna(x.volume) else 0) for a, x in zip(ts, out.itertuples())],
                lines=lines, patterns=sorted(pats, key=lambda p: str(p["time"])), zones=I.support_resistance(df) if len(df) > 80 else [], splits=df.attrs.get("splits", []))


@r.get("/candle/{symbol:path}")
def candle(symbol: str, date: str, tf: str = "1d", c: Ctx = Depends(current)):
    s = symbol.upper()
    df = store.history(c.db, s)
    df = df if not df.empty else store.index_history(c.db, s)
    if tf in ("1w", "1M"):
        df = I.resample(df, tf)
    try:
        x = technical.candle_info(df, date)
    except ValueError as e:
        raise HTTPException(422, "Date sahi nahi") from e
    if not x:
        raise HTTPException(404, "Is din ki candle nahi hai")
    return x


@r.get("/technical/{symbol}")
def tech(symbol: str, c: Ctx = Depends(current)):
    i = ins_or_404(c.db, symbol)
    df = store.history(c.db, i.symbol)
    if df.empty:
        raise HTTPException(404, "Is stock ka price data nahi hai")
    return dict(symbol=i.symbol, name=i.name, **technical.analyze(df, store.index_history(c.db).close))


@r.get("/stock/{symbol}")
def stock(symbol: str, c: Ctx = Depends(current)):
    db, i = c.db, ins_or_404(c.db, symbol)
    s, df = i.symbol, store.history(c.db, i.symbol)
    if df.empty:
        raise HTTPException(404, "Is stock ka price data nahi hai")
    bench = store.index_history(db).close
    a, q, p, src = F.load(db, s)
    m = F.metrics(i, a, q, p)
    st = F.sector_type(i.industry, i.name)
    dt, sn = scanner.snapshots(db).get(s, (None, None))
    pr = F.price_risk(df, bench)
    neg = db.scalar(select(func.count(News.id)).where(News.symbol == s, News.sentiment == "negative", News.importance >= 2, News.published_at > pd.Timestamp.now() - pd.Timedelta(days=60)))
    n = list(db.scalars(select(News).where(News.symbol == s).order_by(News.published_at.desc()).limit(25)))
    pe = [dict(symbol=x.symbol, name=x.name, mcap_cr=NONE(x.mcap / 1e7, 0), **{k: (scanner.snapshots(db).get(x.symbol, (0, {}))[1]).get(k) for k in ("price", "y1", "m1", "risk", "tech_label", "pe", "pb", "roe", "roce", "debt_equity", "volatility")}) for x in F.peers(db, i)]
    held = c.db.scalar(c.q(Trade).where(Trade.symbol == s).limit(1)) is not None or c.db.scalar(c.q(BrokerHolding).where(BrokerHolding.symbol == s).limit(1)) is not None
    out = dict(symbol=s, name=i.name, isin=i.isin, industry=i.industry, sector_type=st, listing=i.listing_date, face_value=i.face_value, mcap_cr=NONE(i.mcap / 1e7, 0) if i.mcap else None, active=i.active, quote=live.quotes(db, [s], c.user.id).get(s), snapshot=sn, snapshot_date=dt,
               metrics=m, assessments=F.assess(m | {"turnover_cr": pr["turnover_cr"]}, st), risk=F.risk_class(pr, m, st, F.reg_news_count(db, s)), value=F.real_value(df, m, st, sn["sector_y1"] if sn else None, neg), scenarios=F.scenarios(m, float(df.close.iloc[-1]), st),
               annual=[dict(period=str(k), **v) for k, v in a.items()], quarterly=[dict(period=str(k), **v) for k, v in q.items()], fund_source=src, field_names=F.FIELDS, dividends=F.dividend_history(db, s)[:24], peers=pe, news=[news_json(x) for x in n], research=scanner.research(s, sn, dt, held) if sn else None,
               events=[dict(date=e.date, title=e.title, kind=e.kind) for e in db.scalars(select(MarketEvent).where(MarketEvent.symbol == s, MarketEvent.date >= now_ist().date()).order_by(MarketEvent.date))], watched=c.db.scalar(c.q(Watch).where(Watch.symbol == s)) is not None,
               not_available=["Management commentary aur auditor observations: annual report PDFs se hi milte hain; NSE announcements mein links dekhein.", "Historical P/E band: point-in-time quarterly profits ka lamba record chahiye."])
    return out


@r.post("/stock/{symbol}/valuation")
def valuation(symbol: str, over: dict = Body(...), c: Ctx = Depends(current)):
    i = ins_or_404(c.db, symbol)
    a, q, p, _ = F.load(c.db, i.symbol)
    df = store.history(c.db, i.symbol)
    keys = {"discount": (6, 30), "terminal": (0, 8), "years": (3, 15), **{f"growth_{k}": (-30, 50) for k in ("bear", "base", "bull")}, **{f"exit_pe_{k}": (1, 150) for k in ("bear", "base", "bull")}}
    o = {}
    for k, v in over.items():
        if k not in keys or not isinstance(v, (int, float)) or not keys[k][0] <= v <= keys[k][1]:
            raise HTTPException(422, f"{k} ki value allowed range mein nahi")
        o[k] = v
    return F.scenarios(F.metrics(i, a, q, p), float(df.close.iloc[-1]), F.sector_type(i.industry, i.name), o)


@r.post("/stock/{symbol}/fundamentals/refresh")
def refresh_f(symbol: str, c: Ctx = Depends(current)):
    i = ins_or_404(c.db, symbol)
    if not live.yahoo_enabled(c.db, c.user.id):
        raise HTTPException(409, "Ye optional data source off hai. Settings → Data sources mein on karein, ya CSV import karein.")
    throttle(f"yf:{c.user.id}", 60, 600)
    try:
        rows = F.fetch_yahoo(i.symbol)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, "Fundamental data provider abhi available nahi") from e
    mine = {(x.period, x.period_end, x.field) for x in c.db.scalars(select(Fundamental).where(Fundamental.symbol == i.symbol, ~Fundamental.source.startswith("Yahoo")))}
    rows = [x for x in rows if (x["period"], x["period_end"], x["field"]) not in mine]      # user-entered figures win
    upsert(c.db, Fundamental, rows, ["symbol", "period", "period_end", "field"])
    c.db.commit()
    return dict(rows=len(rows))


@r.post("/fundamentals/import")
async def import_f(file: UploadFile = File(...), c: Ctx = Depends(current)):
    try:
        rows = importers.parse_fundamentals(await file.read(), file.filename or "")
    except importers.ImportProblem as e:
        raise HTTPException(422, str(e)) from e
    upsert(c.db, Fundamental, rows, ["symbol", "period", "period_end", "field"])
    c.db.commit()
    return dict(rows=len(rows))


FILTERS = ["price", "mcap_cr", "day", "w1", "m1", "m3", "m6", "y1", "rsi", "adx", "atr_pct", "vol_ratio", "turnover_cr", "volatility", "beta", "max_dd", "rs63", "div_yield", "from_high", "above_low", "risk_score", "tech", "supertrend", "pe", "pb", "roe", "roce", "debt_equity", "profit_cagr", "revenue_cagr", "op_margin", "fcf_yield", "quality"]


@r.post("/screener")
def screener(b: dict = Body(...), c: Ctx = Depends(current)):
    fs, out, miss = b.get("filters") or [], [], 0
    for f in fs:
        if f.get("field") not in FILTERS or f.get("op") not in (">", "<") or not isinstance(f.get("value"), (int, float)):
            raise HTTPException(422, "Filter sahi nahi hai")
    inds, risk = set(b.get("industries") or []), set(b.get("risk") or [])
    cols = ["name", "industry", "price", "day", "m1", "y1", "mcap_cr", "rsi", "tech", "tech_label", "risk", "turnover_cr", "spark"]
    cols += [f["field"] for f in fs if f["field"] not in cols]
    dt = None
    for s, (dt, d) in scanner.snapshots(c.db).items():
        if b.get("nifty500") and not d["n500"] or inds and d["industry"] not in inds or risk and d["risk"] not in risk:
            continue
        v = [(d.get(f["field"]), f) for f in fs]
        if any(x is None for x, _ in v):
            miss += 1
            continue
        if all(x > f["value"] if f["op"] == ">" else x < f["value"] for x, f in v):
            out.append(dict(symbol=s, **{k: d.get(k) for k in cols}))
    out.sort(key=lambda x: -(x["mcap_cr"] or 0))
    return dict(total=len(out), rows=out[:300], missing=miss, date=dt, columns=cols)


@r.get("/screener/meta")
def smeta(c: Ctx = Depends(current)):
    ds = [d for _, d in scanner.snapshots(c.db).values()]
    return dict(fields=FILTERS, industries=sorted({d["industry"] for d in ds if d["industry"]}), risks=["Comparatively lower risk", "Moderate risk", "High risk", "Very high risk", "Insufficient information"], fundamentals=sum("pe" in d for d in ds), total=len(ds), indicators=IND)


@r.get("/opportunities")
def opps(cat: str = "breakout", nifty500: bool = True, c: Ctx = Depends(current)):
    sn = scanner.snapshots(c.db)
    n = {k: sum(1 for _, d in sn.values() if (d["n500"] or not nifty500) and f(d)) for k, (_, f) in scanner.CATS.items()}
    have_f = any("pe" in d for _, d in sn.values())
    if cat not in scanner.CATS:
        raise HTTPException(422, "Unknown category")
    f = scanner.CATS[cat][1]
    held = {t.symbol for t in c.all(Trade)}
    rows = [scanner.research(s, d, dt, s in held) for s, (dt, d) in sn.items() if (d["n500"] or not nifty500) and f(d)]
    rows.sort(key=lambda x: (-(x["evidence_score"] or 0), -(x["turnover_cr"] or 0)))
    return dict(categories=[dict(key=k, name=v[0], count=n[k], needs_fundamentals=k in scanner.NEEDS_FUND and not have_f) for k, v in scanner.CATS.items()], rows=rows[:60], total=len(rows),
                note="Evidence score = kitne listed checks pass hue. Ye profit ki probability ya backtested accuracy NAHI hai. Levels hypothetical paper-trade ke liye hain.")


def news_json(n: News):
    return dict(id=n.id, headline=n.headline, body=n.body, source=n.source, official=n.official, link=n.link, symbol=n.symbol, published_at=n.published_at, category=n.category, sentiment=n.sentiment, importance=n.importance, analysis=n.analysis)


@r.get("/news")
def news(scope: str = "important", source: str = "", category: str = "", sentiment: str = "", q: str = "", page: int = 0, c: Ctx = Depends(current)):
    s = select(News)
    if scope == "important":
        s = s.where(News.importance >= 2)
    if scope == "mine":
        s = s.where(News.symbol.in_({t.symbol for t in c.all(Trade)} | {b.symbol for b in c.all(BrokerHolding)} | {w.symbol for w in c.all(Watch)}))
    for k, v in (("source", source), ("category", category), ("sentiment", sentiment)):
        if v:
            s = s.where(getattr(News, k) == v)
    if q:
        s = s.where(News.headline.icontains(q, autoescape=True))
    tot = c.db.scalar(select(func.count()).select_from(s.subquery()))
    rows = c.db.scalars(s.order_by(News.published_at.desc(), News.id).offset(max(page, 0) * 30).limit(30))
    ind = dict(c.db.execute(select(Instrument.symbol, Instrument.industry)).all())
    return dict(total=tot, rows=[news_json(n) | {"industry": ind.get(n.symbol)} for n in rows], sources=[f[0] for f in N.FEEDS], categories=sorted(c.db.scalars(select(News.category).distinct())), now=now_ist().replace(tzinfo=None))


@r.get("/academy")
def academy(c: Ctx = Depends(current)):
    return dict(stats=store.kv_get(c.db, "pattern_stats"), meta={k: dict(name=v[0], bias=v[1], bars=v[2]) for k, v in patterns.META.items()})


@r.get("/academy/{key}")
def academy_one(key: str, c: Ctx = Depends(current)):
    if key not in patterns.META:
        raise HTTPException(404, "Pattern nahi mila")
    ld = store.last_date(c.db)
    if not ld:
        return []
    out = store.cached(("ex", key), lambda: patterns.examples(store.panel(c.db), key))
    for x in out:
        if "candles" not in x:
            h = store.history(c.db, x["symbol"])
            i = h.index.get_indexer([pd.Timestamp(x["date"])])[0]
            x["candles"] = [dict(time=str(d.date()), open=NONE(b.open), high=NONE(b.high), low=NONE(b.low), close=NONE(b.close), volume=float(b.volume)) for d, b in h.iloc[max(0, i - 25):i + 12].iterrows()]
    return out


@r.get("/calendar")
def calendar(days: int = 45, c: Ctx = Depends(current)):
    t, db = now_ist().date(), c.db
    end = t + timedelta(days=min(days, 120))
    mine = {x.symbol for x in c.all(Trade)} | {x.symbol for x in c.all(BrokerHolding)} | {w.symbol for w in c.all(Watch)}
    n5 = set(db.scalars(select(Instrument.symbol).where(Instrument.nifty500)))
    ev = [dict(date=d, kind="holiday", title=f"NSE band: {v}", source="NSE circular") for d, v in HOLIDAYS.items() if t <= d <= end]
    ev += [dict(date=d, kind="macro", title="RBI Monetary Policy decision", source="RBI press release") for d in MPC if t <= d <= end]
    ev += [dict(date=e.date, kind=e.kind, title=e.title, symbol=e.symbol, source=e.source, mine=e.symbol in mine, n500=e.symbol in n5, id=e.id if e.kind == "custom" else None) for e in db.scalars(select(MarketEvent).where(MarketEvent.date >= t, MarketEvent.date <= end))]
    ev += [dict(date=a.ex_date, kind=a.kind if a.kind != "other" else "corporate action", title=a.purpose, symbol=a.symbol, source="NSE corporate actions", mine=a.symbol in mine, n500=a.symbol in n5) for a in db.scalars(select(CorpAction).where(CorpAction.ex_date >= t, CorpAction.ex_date <= end))]
    return dict(events=sorted(ev, key=lambda x: (x["date"], x.get("symbol") or "")), note="CPI, GDP, US Fed jaise dates ka authorised free calendar feed connected nahi hai; aap khud event jod sakte hain.")


@r.post("/calendar")
def add_event(b: dict = Body(...), c: Ctx = Depends(current)):
    try:
        d = date.fromisoformat(b["date"])
        title = str(b["title"]).strip()[:300]
        assert title
    except (KeyError, ValueError, AssertionError) as e:
        raise HTTPException(422, "Date aur title chahiye") from e
    if c.db.scalar(select(MarketEvent).where(MarketEvent.date == d, MarketEvent.kind == "custom", MarketEvent.title == title)):
        raise HTTPException(409, "Ye event pehle se hai")
    c.db.add(MarketEvent(symbol=None, date=d, kind="custom", title=title, source="Aapne joda"))
    c.db.commit()
    return dict(ok=True)


@r.delete("/calendar/{eid}")
def del_event(eid: int, c: Ctx = Depends(current)):
    e = c.db.get(MarketEvent, eid)
    if e and e.kind == "custom":
        c.db.delete(e)
        c.db.commit()
    return dict(ok=True)


@r.get("/dividend-stocks")
def dividend_stocks(c: Ctx = Depends(current)):
    db, t = c.db, now_ist().date()
    up = store.dividends(db, CorpAction.ex_date >= t)
    q = store.eod_quotes(db)
    sn = scanner.snapshots(db)
    return dict(upcoming=[dict(symbol=a.symbol, ex_date=a.ex_date, amount=a.amount, purpose=a.purpose, price=q.get(a.symbol, {}).get("price"), yield_pct=NONE(a.amount / q[a.symbol]["price"] * 100) if a.amount and a.symbol in q else None) for a in up],
                top=sorted([dict(symbol=s, name=d["name"], price=d["price"], div_yield=d["div_yield"], y1=d["y1"], risk=d["risk"]) for s, (_, d) in sn.items() if d["n500"] and d["div_yield"]], key=lambda x: -x["div_yield"])[:25])


@r.get("/new-listings")
def new_listings(c: Ctx = Depends(current)):
    return store.cached("listings", lambda: _listings(c.db))


def _listings(db):
    out = []
    for i in db.scalars(select(Instrument).where(Instrument.listing_date >= now_ist().date() - timedelta(days=365), Instrument.active).order_by(Instrument.listing_date.desc())):
        h = store.history(db, i.symbol)
        if len(h) < 2 or (h.index[0].date() - i.listing_date).days > 5:
            continue
        o, cl = float(h.open.iloc[0]), float(h.close.iloc[-1])
        out.append(dict(symbol=i.symbol, name=i.name, listed=i.listing_date, list_open=NONE(o), first_close=NONE(h.close.iloc[0]), price=NONE(cl), since_open=NONE((cl / o - 1) * 100), max_dd=NONE(I.drawdown(h.close).min() * 100), turnover_cr=NONE(h.turnover.tail(20).median() / 1e7)))
    return out
