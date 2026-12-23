"""Composes engines into the views the API and the assistant share, so both always show the same numbers."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D

import numpy as np
import pandas as pd
from sqlalchemy import select

from .engines import portfolio as PF
from .engines import scanner
from .engines.charges import r2
from .market import live, store
from .market.calendar import now_ist
from .models import BrokerHolding, CashFlow, CorpAction, FinanceItem, FinanceTxn, Instrument, MarketEvent, MFHolding, MFNav, NetWorthPoint, Trade

Z = D(0)
fl = lambda x, n=2: None if x is None or not np.isfinite(float(x)) else round(float(x), n)  # noqa: E731


def book_for(ctx):
    trades = sorted(ctx.all(Trade), key=lambda t: (t.date, t.time or "", t.id))
    splits = {}
    for s in {t.symbol for t in trades}:
        splits[s] = [(date.fromisoformat(a), k) for a, k in store.history(ctx.db, s).attrs.get("splits", [])]
    return trades, PF.build_book(trades, splits, ctx.setting("charge_rates") or None)


def portfolio(ctx) -> dict:
    db = ctx.db
    trades, book = book_for(ctx)
    flows = ctx.all(CashFlow)
    ins = {i.symbol: i for i in db.scalars(select(Instrument))}
    held = {s: ls for s, ls in book.lots.items() if ls}
    reported = defaultdict(list)
    for b in ctx.all(BrokerHolding):
        reported[b.symbol].append(b)
    src = "trades" if trades else "holdings file" if reported else "none"
    if not trades:
        held = {s: [PF.Lot(b.qty, b.avg_price, b.as_of, Z) for b in bs] for s, bs in reported.items()}
    qs, snaps = live.quotes(db, list(held), ctx.user.id), scanner.snapshots(db)
    hs, unpriced = [], []
    inv = cur = day = Z
    day_known = True
    for s, ls in sorted(held.items()):
        q = sum((x.qty for x in ls), Z)
        cost = sum((x.qty * x.price for x in ls), Z)
        qt = qs.get(s)
        sn = snaps.get(s, (None, {}))[1]
        val = q * D(str(qt["price"])) if qt else None
        dv = q * D(str(qt["change"])) if qt and qt["change"] is not None and not qt["stale"] else None
        inv += cost
        if val is None:
            unpriced.append(s)
        else:
            cur += val
        if dv is None:
            day_known = False
        else:
            day += dv
        hs.append(dict(symbol=s, name=ins[s].name if s in ins else s, sector=(ins[s].industry if s in ins else None) or "Unclassified", qty=q, avg=r2(cost / q), invested=r2(cost), price=qt["price"] if qt else None, value=r2(val) if val is not None else None,
                       pnl=r2(val - cost) if val is not None else None, pnl_pct=fl((val / cost - 1) * 100) if val is not None and cost else None, day=r2(dv) if dv is not None else None, day_pct=qt["pct"] if qt else None, stale=qt["stale"] if qt else None, as_of=qt["as_of"] if qt else None,
                       source=qt["source"] if qt else None, kind=qt["kind"] if qt else None, since=min(x.date for x in ls), lots=[dict(date=x.date, qty=x.qty, price=r2(x.price)) for x in ls] if trades else [], risk=sn.get("risk"), risk_score=sn.get("risk_score"), turnover_cr=sn.get("turnover_cr"), volatility=sn.get("volatility"), beta=sn.get("beta"), spark=sn.get("spark")))
    for h in hs:
        h["weight"] = fl(h["value"] / cur * 100) if h["value"] is not None and cur else None
    cost_priced = sum((h["invested"] for h in hs if h["value"] is not None), Z)
    trips = PF.round_trips(book.closed)
    realised = sum((c["gross"] for c in book.closed), Z)
    divs = PF.dividends(book, store.dividends(db, CorpAction.symbol.in_(list(book.qty_steps)))) if trades else []
    past = [x for x in divs if x["ex_date"] <= now_ist().date()]
    div_tot = sum((x["amount"] for x in past), Z)
    unreal = cur - cost_priced
    # equity curve
    eq = pd.DataFrame()
    bench = store.index_history(db)
    if trades and len(bench):
        px = {s: store.raw_history(db, s).close for s in book.qty_steps}
        eq = PF.equity_series(book, px, bench.index, flows)
    dep, wd = sum((c.amount for c in flows if c.kind == "deposit"), Z), sum((c.amount for c in flows if c.kind == "withdrawal"), Z)
    cash_mode = eq.attrs.get("mode") == "cash" if len(eq) else False
    cash = r2(D(str(eq.cash.iloc[-1]))) if cash_mode else None
    if len(eq) or trades:
        if cash_mode:
            cf = [(c.date, -float(c.amount) if c.kind == "deposit" else float(c.amount)) for c in flows if c.kind in ("deposit", "withdrawal")]
            end = float(cur + (cash or 0))
        else:
            cf = [(d, float(v[1] - v[0] - book.day_charges[d])) for d, v in book.flows.items()]
            end = float(cur)
        xi = PF.xirr(cf + [(now_ist().date(), end)]) if not unpriced else None
    else:
        xi = None
    cagr = None
    if len(eq) and (eq.index[-1] - eq.index[0]).days >= 365:
        cagr = (float(eq["index"].iloc[-1]) / 100) ** (365.25 / (eq.index[-1] - eq.index[0]).days) - 1
    known = src == "trades"
    net = realised + unreal - book.charges + div_tot if known else None
    prev = cur - day
    closed_cost = sum((t["cost"] for t in trips), Z)
    best = max((h for h in hs if h["pnl_pct"] is not None), key=lambda h: h["pnl_pct"], default=None)
    worst = min((h for h in hs if h["pnl_pct"] is not None), key=lambda h: h["pnl_pct"], default=None)
    sectors = defaultdict(lambda: Z)
    risks = defaultdict(lambda: Z)
    for h in hs:
        sectors[h["sector"]] += h["value"] or Z
        risks[h["risk"] or "Insufficient information"] += h["value"] or Z
    conc = PF.concentration([float(h["value"]) for h in hs if h["value"]])
    recon = []
    if trades and reported:
        for s in sorted(set(held) | set(reported)):
            a, b = sum((x.qty for x in held.get(s, [])), Z), sum((x.qty for x in reported.get(s, [])), Z)
            if a != b:
                recon.append(dict(symbol=s, from_trades=a, from_broker=b, diff=a - b))
    warn = []
    if book.unmatched:
        warn.append(f"{len(book.unmatched)} sale ki kharidari tradebook mein nahi hai ({', '.join(sorted({u['symbol'] for u in book.unmatched})[:5])}). Inka profit calculate NAHI kiya gaya. Purani tradebook import karein.")
    if unpriced:
        warn.append(f"In stocks ka market price nahi mila: {', '.join(unpriced[:6])}. Ye current value mein shaamil nahi hain.")
    if book.charges_est:
        warn.append(f"₹{book.charges_est:,.2f} ke charges estimate hain (file mein charges nahi the).")
    if trades and flows and not cash_mode:
        warn.append("Deposits/withdrawals entries adhuri lagti hain (cash negative ban raha tha), isliye return sirf holdings ke aadhar par nikala gaya.")
    if recon:
        warn.append(f"{len(recon)} stocks mein tradebook aur broker holdings ki quantity match nahi karti.")
    ends = max((h["as_of"] for h in hs if h["as_of"]), default=None)
    d = lambda x: r2(x) if known else None  # noqa: E731
    return dict(source=src, as_of=ends, mode=eq.attrs.get("mode") if len(eq) else None, holdings=hs, warnings=warn, reconciliation=recon, trips=trips, unmatched=book.unmatched, dividends=divs, book=book, eq=eq, trades=trades,
                totals=dict(invested=r2(inv), current=r2(cur), cash=cash, day=r2(day) if day_known or day else None, day_partial=not day_known, day_pct=fl(day / prev * 100) if prev > 0 and hs else None, unrealised=r2(unreal) if hs else (Z if known else None), realised=d(realised), charges=d(book.charges),
                            charges_estimated=d(book.charges_est), brokerage=d(book.brokerage), taxes=d(book.charges - book.brokerage), dividends=d(div_tot), net=d(net) if net is not None else None, deposits=r2(dep), withdrawals=r2(wd), xirr=fl(xi * 100) if xi is not None else None, cagr=fl(cagr * 100) if cagr is not None else None,
                            total_return=fl(net / (inv + closed_cost) * 100) if net is not None and inv + closed_cost else None, twr=fl(eq["index"].iloc[-1] - 100) if len(eq) else None, max_drawdown=fl(eq.drawdown.min()) if len(eq) else None, drawdown=fl(eq.drawdown.iloc[-1]) if len(eq) else None,
                            exposure=fl(cur / (cur + cash) * 100) if cash is not None and cur + cash else None, **PF.period_pnl(eq, now_ist().date())),
                stats=PF.trip_stats(trips), concentration=conc, best=best and dict(symbol=best["symbol"], pct=best["pnl_pct"], pnl=best["pnl"]), worst=worst and dict(symbol=worst["symbol"], pct=worst["pnl_pct"], pnl=worst["pnl"]),
                sectors=sorted([dict(name=k, value=r2(v), pct=fl(v / cur * 100) if cur else 0) for k, v in sectors.items() if v], key=lambda x: -x["value"]), risk_mix=[dict(name=k, value=r2(v), pct=fl(v / cur * 100) if cur else 0) for k, v in risks.items() if v])


def mf_view(ctx) -> dict:
    out = []
    for h in ctx.all(MFHolding, MFHolding.name):
        n = ctx.db.get(MFNav, h.code)
        v = r2(h.units * n.nav) if n else None
        out.append(dict(id=h.id, code=h.code, name=h.name, units=h.units, invested=h.invested, nav=n.nav if n else None, nav_date=n.date if n else None, value=v, gain=r2(v - h.invested) if v is not None else None, gain_pct=fl((v / h.invested - 1) * 100) if v is not None and h.invested else None, category=n.category if n else None, folio=h.folio))
    return dict(items=out, invested=sum((x["invested"] for x in out), Z), value=sum((x["value"] or Z for x in out), Z), missing=[x["name"] for x in out if x["value"] is None])


def finance(ctx, pf=None) -> dict:
    pf, mf = pf or portfolio(ctx), mf_view(ctx)
    items, tx = ctx.all(FinanceItem, FinanceItem.kind, FinanceItem.category), ctx.all(FinanceTxn, FinanceTxn.date)
    assets, liab = [i for i in items if i.kind == "asset"], [i for i in items if i.kind == "liability"]
    auto = []
    if pf["holdings"]:
        auto.append(dict(name="Stocks (portfolio se)", category="Stocks", amount=pf["totals"]["current"]))
    if pf["totals"]["cash"] is not None and pf["totals"]["cash"] > 0:
        auto.append(dict(name="Trading account cash", category="Trading cash", amount=pf["totals"]["cash"]))
    if mf["items"]:
        auto.append(dict(name="Mutual funds (AMFI NAV)", category="Mutual funds", amount=mf["value"]))
    ta, tl = sum((i.amount for i in assets), Z) + sum((a["amount"] for a in auto), Z), sum((i.amount for i in liab), Z)
    any_ = bool(items or auto)
    mon = defaultdict(lambda: dict(income=Z, expense=Z, essential=Z, transfer=Z))
    cats = defaultdict(lambda: Z)
    today = now_ist().date()
    recent = (today.replace(day=1) - timedelta(days=80)).replace(day=1)
    for t in tx:
        m = mon[t.date.strftime("%Y-%m")]
        m[t.kind] += t.amount
        if t.kind == "expense":
            m["essential"] += t.amount if t.essential else Z
            if t.date >= recent:
                cats[t.category] += t.amount
    keys = sorted(mon)[-12:]
    full = [k for k in keys if k < today.strftime("%Y-%m")][-3:] or keys[-1:]
    av = lambda f: r2(sum((mon[k][f] for k in full), Z) / len(full)) if full else None  # noqa: E731
    inc, exp, ess = av("income"), av("expense"), av("essential")
    emi = sum((i.emi for i in liab if i.emi), Z)
    ef = sum((i.amount for i in assets if i.category == "Emergency fund"), Z)
    return dict(net_worth=r2(ta - tl) if any_ else None, assets=r2(ta), liabilities=r2(tl), auto=auto, items=items, mf=mf, months=[dict(month=k, **{a: r2(b) for a, b in mon[k].items()}) for k in keys], categories=sorted([dict(name=k, value=v) for k, v in cats.items()], key=lambda x: -x["value"]),
                avg_income=inc, avg_expense=exp, avg_essential=ess, months_used=full, savings_rate=fl((inc - exp) / inc * 100) if inc else None, emi=r2(emi), dti=fl(emi / inc * 100) if inc else None, cash_flow=r2(inc - exp) if inc is not None else None, emergency_fund=r2(ef), emergency_months=fl(ef / ess, 1) if ess else None,
                history=[dict(date=p.date, assets=p.assets, liabilities=p.liabilities, net=p.assets - p.liabilities) for p in ctx.all(NetWorthPoint, NetWorthPoint.date)], incomplete=[n for n, c in (("Income/expense entries", tx), ("Bank balance ya assets", assets), ("Emergency fund", ef)) if not c],
                note="Emergency fund, EMI aur zaroori kharche trading capital mein kabhi count nahi hote.")


def record_net_worth(ctx):
    f = finance(ctx)
    if f["net_worth"] is None:
        return
    t = now_ist().date()
    p = ctx.db.scalar(ctx.q(NetWorthPoint).where(NetWorthPoint.date == t))
    if p:
        p.assets, p.liabilities = f["assets"], f["liabilities"]
        ctx.db.commit()
    else:
        ctx.add(NetWorthPoint, date=t, assets=f["assets"], liabilities=f["liabilities"])


def upcoming(ctx, symbols, days=45) -> list[dict]:
    if not symbols:
        return []
    t, db, out = now_ist().date(), ctx.db, []
    for a in db.scalars(select(CorpAction).where(CorpAction.symbol.in_(symbols), CorpAction.ex_date >= t, CorpAction.ex_date <= t + timedelta(days=days))):
        out.append(dict(symbol=a.symbol, date=a.ex_date, kind=a.kind, title=a.purpose))
    for e in db.scalars(select(MarketEvent).where(MarketEvent.symbol.in_(symbols), MarketEvent.date >= t, MarketEvent.date <= t + timedelta(days=days))):
        out.append(dict(symbol=e.symbol, date=e.date, kind="board meeting", title=e.title))
    seen, res = set(), []
    for x in sorted(out, key=lambda x: (x["date"], x["symbol"], x["title"])):
        if (x["symbol"], x["date"], x["kind"]) not in seen:
            seen.add((x["symbol"], x["date"], x["kind"]))
            res.append(x)
    return res


def risk_view(ctx, pf=None) -> dict:
    pf = pf or portfolio(ctx)
    hs, db = [h for h in pf["holdings"] if h["value"]], ctx.db
    if not hs:
        return dict(empty=True)
    tot = sum((h["value"] for h in hs), Z)
    w = {h["symbol"]: float(h["value"] / tot) for h in hs}
    top = sorted(w, key=w.get, reverse=True)[:12]
    rets = pd.DataFrame({s: store.history(db, s).close.tail(251) for s in w}).pct_change(fill_method=None).iloc[1:]
    ok = [s for s in rets if rets[s].notna().sum() >= 120]
    vol = var95 = None
    if ok:
        R = rets[ok].fillna(0)
        ww = np.array([w[s] for s in ok])
        p = R.values @ (ww / ww.sum())
        vol, var95 = float(p.std() * np.sqrt(252) * 100), float(-np.percentile(p, 5) * 100)
    cor = rets[[s for s in top if s in ok]].corr(min_periods=60)
    beta = [(w[h["symbol"]], h["beta"]) for h in hs if h["beta"] is not None]
    pb = sum(a * b for a, b in beta) / sum(a for a, _ in beta) if beta else None
    fv = float(tot)
    scen = [dict(name=f"NIFTY {m}%", loss=fl(fv * pb * m / 100)) for m in (-5, -10, -20)] if pb is not None else []
    scen.append(dict(name=f"Sabse bada stock ({top[0]}) -20%", loss=fl(-fv * w[top[0]] * .2)))
    sec = pf["sectors"][0]
    scen.append(dict(name=f"Sabse bada sector ({sec['name']}) -15%", loss=fl(-float(sec["value"]) * .15)))
    liq = [dict(symbol=h["symbol"], days=fl(float(h["value"]) / (h["turnover_cr"] * 1e7 * .1), 2) if h["turnover_cr"] else None, turnover_cr=h["turnover_cr"]) for h in hs]
    flags = []
    if w[top[0]] > .2:
        flags.append(f"{top[0]} akela portfolio ka {w[top[0]] * 100:.0f}% hai. Ek company ki buri khabar poore portfolio ko hila sakti hai.")
    if sec["pct"] > 35:
        flags.append(f"{sec['name']} sector {sec['pct']:.0f}% hai: sector risk zyada.")
    pairs = [(a, b, cor.loc[a, b]) for i, a in enumerate(cor) for b in list(cor)[i + 1:] if cor.loc[a, b] > .7]
    if pairs:
        a, b, c = max(pairs, key=lambda x: x[2])
        flags.append(f"{len(pairs)} jodi stocks saath-saath chalte hain (jaise {a} aur {b}: {c:.2f}). Ye asli diversification nahi hai.")
    for x in liq:
        if x["days"] and x["days"] > 1:
            flags.append(f"{x['symbol']} bechne mein {x['days']:.0f} din lag sakte hain (kam liquidity).")
    return dict(empty=False, exposure=r2(tot), exposure_pct=pf["totals"]["exposure"], cash=pf["totals"]["cash"], volatility=fl(vol) if vol else None, var95_pct=fl(var95) if var95 else None, var95=fl(fv * var95 / 100) if var95 else None, beta=fl(pb) if pb is not None else None, max_drawdown=pf["totals"]["max_drawdown"], drawdown=pf["totals"]["drawdown"],
                positions=[dict(symbol=h["symbol"], weight=h["weight"], value=h["value"], risk=h["risk"], volatility=h["volatility"], risk_share=None) for h in sorted(hs, key=lambda h: -h["value"])], sectors=pf["sectors"], concentration=pf["concentration"], correlation=dict(symbols=list(cor), matrix=[[fl(x) for x in r] for r in cor.values]),
                liquidity=liq, scenarios=scen, flags=flags, events=upcoming(ctx, [h["symbol"] for h in hs], 14), leverage="Holdings delivery mein hain; broker margin data connected nahi hai.", risk_mix=pf["risk_mix"], uncovered=[s for s in w if s not in ok])
