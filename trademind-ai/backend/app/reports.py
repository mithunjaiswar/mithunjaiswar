"""Pre-market brief, close summary and weekly review. Stored so that each day's report stays as it was written."""
from datetime import timedelta

from sqlalchemy import select

from . import service
from .engines import journal as J
from .engines import paper, scanner
from .market import live, store
from .market.calendar import MPC, is_trading_day, next_trading_day, now_ist
from .models import Journal, News, PaperAccount, Report, Watch


def jsonable(x):
    from fastapi.encoders import jsonable_encoder
    from decimal import Decimal
    return jsonable_encoder(x, custom_encoder={Decimal: float})


def indices(db, names=("NIFTY 50", "NIFTY BANK", "NIFTY MIDCAP 100", "INDIA VIX")):
    out = []
    for n in names:
        h = store.index_history(db, n)
        if len(h) > 1:
            out.append(dict(name=n, close=round(float(h.close.iloc[-1]), 2), pct=round((h.close.iloc[-1] / h.close.iloc[-2] - 1) * 100, 2), date=str(h.index[-1].date())))
    return out


def opportunities(ctx, limit=6, held=()):
    sn = scanner.snapshots(ctx.db)
    c = [scanner.research(s, d, dt, s in held) for s, (dt, d) in sn.items() if d["n500"] and d["events"]]
    order = {"Potential bullish setup": 0, "Wait for confirmation": 1}
    return sorted([x for x in c if x["label"] in order], key=lambda x: (order[x["label"]], -x["evidence_score"]))[:limit]


def build(ctx, kind: str) -> dict:
    db, now = ctx.db, now_ist()
    p = service.portfolio(ctx)
    held = {h["symbol"] for h in p["holdings"]}
    watch = {w.symbol for w in ctx.all(Watch)}
    since = now.replace(tzinfo=None) - timedelta(hours=18 if kind != "weekly" else 168)
    nq = select(News).where(News.published_at >= since, News.importance >= 2).order_by(News.importance.desc(), News.published_at.desc())
    news = list(db.scalars(nq.where(News.symbol.in_(held | watch)).limit(12))) if held | watch else []
    big = list(db.scalars(nq.limit(12)))
    nj = lambda n: dict(headline=n.headline, source=n.source, official=n.official, at=n.published_at, symbol=n.symbol, sentiment=n.sentiment, link=n.link)  # noqa: E731
    t = p["totals"]
    d = dict(kind=kind, generated=now.isoformat(), feed=live.feed_status(db, ctx.user.id), indices=indices(db), portfolio=dict(value=t["current"], day=t["day"], day_pct=t["day_pct"], net=t["net"], as_of=p["as_of"]), my_news=[nj(n) for n in news], top_news=[nj(n) for n in big],
             events=service.upcoming(ctx, list(held | watch), 7), mpc=[str(x) for x in MPC if now.date() <= x <= now.date() + timedelta(days=7)])
    if kind == "premarket":
        r = service.risk_view(ctx, p)
        d |= dict(session=str(now.date() if is_trading_day(now.date()) else next_trading_day(now.date())), risk_flags=r.get("flags", []), watchlist=[dict(symbol=s, **{k: v for k, v in scanner.snapshots(db)[s][1].items() if k in ("price", "day", "tech_label", "support", "resistance")}) for s in sorted(watch) if s in scanner.snapshots(db)],
                  gap_note="Gap ka anumaan ke liye GIFT NIFTY/global live data chahiye, jo connected nahi hai. Isliye koi gap number nahi dikhaya gaya.")
    if kind in ("close", "weekly"):
        b = scanner.breadth(db)
        b.pop("history")
        hs = sorted([h for h in p["holdings"] if h["day"] is not None], key=lambda h: h["day"])
        d |= dict(breadth=b, losers=[dict(symbol=h["symbol"], day=h["day"], pct=h["day_pct"]) for h in hs[:3] if h["day"] < 0], gainers=[dict(symbol=h["symbol"], day=h["day"], pct=h["day_pct"]) for h in hs[::-1][:3] if h["day"] > 0],
                  paper=[dict(name=a.name, equity=(a.state or {}).get("equity", str(a.capital)), capital=a.capital, day=paper.performance(db, a).get("day_pnl"), note=(a.state or {}).get("cooldown_reason")) for a in ctx.all(PaperAccount) if a.active], research=opportunities(ctx, 6, held))
    if kind == "weekly":
        d |= dict(review=J.weekly(p["trades"], p["trips"], now.date(), ctx.all(Journal)), week_pnl=t["week"], month_pnl=t["month"], finance={k: v for k, v in service.finance(ctx, p).items() if k in ("net_worth", "savings_rate", "emergency_months", "avg_income", "avg_expense")})
    d = jsonable(d)
    row = db.scalar(ctx.q(Report).where(Report.kind == kind, Report.date == now.date()))
    if row:
        row.data = d
        db.commit()
    else:
        row = ctx.add(Report, kind=kind, date=now.date(), data=d)
    return dict(id=row.id, date=str(row.date), kind=kind, data=d)
