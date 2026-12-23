"""Portfolio accounting: FIFO lots, realised/unrealised P&L, charges, equity curve, XIRR, drawdown.

Money is Decimal end to end. Only return series and ratios are floats.
Rules:
  * Same-day buys and sells in a stock are matched first (intraday); the rest is delivery, FIFO.
  * Splits and bonuses change lot quantity and price on the ex-date.
  * A sale without a matching purchase is reported, never turned into profit.
  * Deposits and withdrawals are flows, never returns.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal as D

import numpy as np
import pandas as pd

from .charges import compute, r2

Z = D(0)


@dataclass
class Lot:
    qty: D
    price: D
    date: date
    chg: D          # buy charge per share
    strategy: str | None = None


@dataclass
class Book:
    lots: dict = field(default_factory=lambda: defaultdict(list))
    closed: list = field(default_factory=list)
    unmatched: list = field(default_factory=list)
    charges: D = Z
    charges_est: D = Z
    brokerage: D = Z
    brokerage_known: bool = True
    qty_steps: dict = field(default_factory=lambda: defaultdict(list))     # symbol -> [(date, qty)]
    flows: dict = field(default_factory=lambda: defaultdict(lambda: [Z, Z]))  # date -> [bought, sold]
    day_charges: dict = field(default_factory=lambda: defaultdict(lambda: Z))
    turnover: D = Z


def trade_charge(t, intraday_qty: D, rates=None, dp=True) -> tuple[D, D, bool]:
    """(total, brokerage, estimated?) for one trade; the contract note wins over the estimate."""
    if t.charges is not None:
        return t.charges, (t.brokerage if t.brokerage is not None else Z), False
    a = compute(t.side, intraday_qty, t.price, True, t.exchange, rates) if intraday_qty else None
    rest = t.qty - intraday_qty
    b = compute(t.side, rest, t.price, False, t.exchange, rates, dp) if rest else None
    return sum((x["total"] for x in (a, b) if x), Z), sum((x["brokerage"] for x in (a, b) if x), Z), True


def build_book(trades, splits: dict[str, list[tuple[date, float]]] | None = None, rates=None) -> Book:
    book, splits = Book(), splits or {}
    days: dict = defaultdict(list)
    for t in trades:
        days[(t.date, t.symbol)].append(t)
    pending = {s: sorted(v) for s, v in splits.items()}

    def apply_splits(sym, upto):
        acts = pending.get(sym, [])
        while acts and acts[0][0] <= upto:
            ex, k = acts.pop(0)
            kd = D(repr(k))
            lots = book.lots[sym]
            for lot in lots:
                lot.qty = (lot.qty / kd).quantize(D("0.0001"))
                near = lot.qty.to_integral_value()
                if abs(lot.qty - near) < D("0.001"):     # 1/(1/3) style repeating factors
                    lot.qty = near
                lot.price, lot.chg = lot.price * kd, lot.chg * kd
            if lots:
                book.qty_steps[sym].append((ex, sum(x.qty for x in lots)))

    for (d, sym), ts in sorted(days.items(), key=lambda x: x[0]):
        apply_splits(sym, d)
        buys, sells = [t for t in ts if t.side == "BUY"], [t for t in ts if t.side == "SELL"]
        bq, sq = sum((t.qty for t in buys), Z), sum((t.qty for t in sells), Z)
        intra = min(bq, sq)
        info = {}
        for grp, total in ((buys, bq), (sells, sq)):
            left, dp = intra, True
            for t in sorted(grp, key=lambda t: t.time or ""):
                iq = min(t.qty, left)
                left -= iq
                tot, brk, est = trade_charge(t, iq, rates, dp)
                dp = dp and t.qty == iq
                info[id(t)] = tot
                book.charges += tot
                book.day_charges[d] += tot
                book.brokerage += brk
                book.charges_est += tot if est else Z
                book.brokerage_known &= est or t.brokerage is not None
                book.turnover += t.qty * t.price
        bv, sv = sum((t.qty * t.price for t in buys), Z), sum((t.qty * t.price for t in sells), Z)
        bc, sc = sum((info[id(t)] for t in buys), Z), sum((info[id(t)] for t in sells), Z)
        book.flows[d][0] += bv
        book.flows[d][1] += sv
        strat = next((t.strategy for t in ts if t.strategy), None)
        if intra:
            bp, sp = bv / bq, sv / sq
            chg = bc / bq * intra + sc / sq * intra
            book.closed.append(dict(symbol=sym, qty=intra, buy_date=d, sell_date=d, buy=bp, sell=sp, gross=(sp - bp) * intra,
                                    charges=chg, net=(sp - bp) * intra - chg, days=0, kind="intraday", strategy=strat,
                                    time=min((t.time for t in ts if t.time), default=None)))
        if bq > intra:
            book.lots[sym].append(Lot(bq - intra, bv / bq, d, bc / bq, strat))
        if sq > intra:
            need, sp = sq - intra, sv / sq
            lots = book.lots[sym]
            while need > 0 and lots:
                lot = lots[0]
                q = min(need, lot.qty)
                chg = (lot.chg + sc / sq) * q
                book.closed.append(dict(symbol=sym, qty=q, buy_date=lot.date, sell_date=d, buy=lot.price, sell=sp,
                                        gross=(sp - lot.price) * q, charges=chg, net=(sp - lot.price) * q - chg,
                                        days=(d - lot.date).days, kind="delivery", strategy=strat or lot.strategy,
                                        time=min((t.time for t in sells if t.time), default=None)))
                lot.qty -= q
                need -= q
                if lot.qty == 0:
                    lots.pop(0)
            if need > 0:
                book.unmatched.append(dict(symbol=sym, date=d, qty=need, price=sp))
                book.flows[d][1] -= need * sp          # we do not know this position: keep it out of returns
        book.qty_steps[sym].append((d, sum((x.qty for x in book.lots[sym]), Z)))
    for sym in list(pending):
        apply_splits(sym, date.max)
    return book


def round_trips(closed) -> list[dict]:
    """One row per stock per exit day: how a person counts "a trade"."""
    g: dict = {}
    for c in closed:
        k = (c["symbol"], c["sell_date"], c["kind"])
        r = g.get(k)
        if not r:
            g[k] = dict(c, cost=c["buy"] * c["qty"], proceeds=c["sell"] * c["qty"])
        else:
            for f in ("qty", "gross", "charges", "net"):
                r[f] += c[f]
            r["cost"] += c["buy"] * c["qty"]
            r["proceeds"] += c["sell"] * c["qty"]
            r["buy_date"] = min(r["buy_date"], c["buy_date"])
            r["days"] = max(r["days"], c["days"])
    out = []
    for r in g.values():
        r["buy"], r["sell"] = r["cost"] / r["qty"], r["proceeds"] / r["qty"]
        r["ret_pct"] = float(r["net"] / r["cost"] * 100) if r["cost"] else None
        out.append(r)
    return sorted(out, key=lambda r: (r["sell_date"], r["time"] or "", r["symbol"]))


def trip_stats(trips) -> dict:
    n = len(trips)
    w, l = [t["net"] for t in trips if t["net"] > 0], [t["net"] for t in trips if t["net"] < 0]
    return dict(count=n, wins=len(w), losses=len(l), win_rate=round(len(w) / n * 100, 1) if n else None,
                avg_profit=r2(sum(w, Z) / len(w)) if w else None, avg_loss=r2(sum(l, Z) / len(l)) if l else None,
                profit_factor=round(float(sum(w, Z) / -sum(l, Z)), 2) if l and w else None,
                expectancy=r2(sum((t["net"] for t in trips), Z) / n) if n else None)


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """Annualised money-weighted return. None when undefined (one-sided flows or less than 30 days)."""
    flows = [(d, float(a)) for d, a in flows if a]
    if not flows or min(a for _, a in flows) >= 0 or max(a for _, a in flows) <= 0:
        return None
    t0 = min(d for d, _ in flows)
    if (max(d for d, _ in flows) - t0).days < 30:
        return None

    def npv(r):
        return sum(a / (1 + r) ** ((d - t0).days / 365) for d, a in flows)
    lo, hi = -0.9999, 1.0
    while npv(lo) * npv(hi) > 0:
        hi *= 2
        if hi > 1e6:
            return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def equity_series(book: Book, prices: dict[str, pd.Series], calendar: pd.DatetimeIndex, cashflows=None) -> pd.DataFrame:
    """Daily holdings value, P&L and time-weighted return index.

    prices: raw (unadjusted) closes. qty_steps are raw quantities on each date, so value = qty x raw close.
    """
    if not book.flows:
        return pd.DataFrame()
    start = min(book.flows)
    if cashflows:
        start = min(start, min(c.date for c in cashflows))
    cal = calendar[calendar >= pd.Timestamp(start)]
    extra = [pd.Timestamp(d) for d in book.flows if pd.Timestamp(d) not in cal and pd.Timestamp(d) >= pd.Timestamp(start)]
    cal = cal.union(pd.DatetimeIndex(extra))
    if not len(cal):
        return pd.DataFrame()
    val = pd.Series(0.0, cal)
    for sym, steps in book.qty_steps.items():
        q = pd.Series({pd.Timestamp(d): float(x) for d, x in steps})
        q = q[~q.index.duplicated(keep="last")].reindex(cal.union(q.index)).ffill().reindex(cal).fillna(0)
        if (q == 0).all():
            continue
        px = prices.get(sym)
        if px is None or px.empty:            # no market price: carry at cost, flagged by the caller
            avg = sum((x.price * x.qty for x in book.lots[sym]), Z) / (sum((x.qty for x in book.lots[sym]), Z) or 1)
            val += q * float(avg)
        else:
            p = px.reindex(cal.union(px.index)).ffill().reindex(cal)
            val += q * p.fillna(0)
    df = pd.DataFrame({"holdings": val})
    s = lambda i: pd.Series({pd.Timestamp(d): float(v[i]) for d, v in book.flows.items()}).reindex(cal).fillna(0)  # noqa: E731
    df["buy"], df["sell"] = s(0), s(1)
    df["charges"] = pd.Series({pd.Timestamp(d): float(v) for d, v in book.day_charges.items()}).reindex(cal).fillna(0)
    prev = df.holdings.shift().fillna(0)
    df["pnl"] = df.holdings - prev - df.buy + df.sell - df.charges
    df["dep"] = df["wd"] = 0.0
    mode = "holdings"
    if cashflows:
        dep, wd, oth = (pd.Series(0.0, cal) for _ in range(3))
        for c in cashflows:
            i = cal.searchsorted(pd.Timestamp(c.date))
            if i >= len(cal):
                continue
            {"deposit": dep, "withdrawal": wd}.get(c.kind, oth).iloc[i] += float(c.amount) * (-1 if c.kind == "charge" else 1)
        cash = (dep - wd + oth - df.buy + df.sell - df.charges).cumsum()
        df["cash"] = cash
        if cash.min() > -0.01 * max(df.holdings.max(), 1) and dep.sum() > 0:
            mode = "cash"
            df["dep"], df["wd"] = dep, wd
            df["pnl"] += oth
            df["equity"] = df.holdings + cash
            base = df.equity.shift().fillna(0) + dep
            r = ((df.equity + wd) / base.where(base > 0) - 1).fillna(0)
    if mode == "holdings":
        df["equity"] = df.holdings
        base = prev + df.buy
        r = ((df.holdings + df.sell - df.charges) / base.where(base > 0) - 1).fillna(0)
    df["ret"], df["index"] = r, (1 + r).cumprod() * 100
    df["drawdown"] = (df["index"] / np.maximum(df["index"].cummax(), 100) - 1) * 100
    df.attrs["mode"] = mode
    return df


def period_pnl(eq: pd.DataFrame, today: date) -> dict:
    if eq.empty:
        return dict(week=None, month=None, year=None)
    wk = today - timedelta(days=today.weekday())
    fy = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    g = lambda d: round(float(eq.pnl[eq.index >= pd.Timestamp(d)].sum()), 2)  # noqa: E731
    return dict(week=g(wk), month=g(today.replace(day=1)), year=g(today.replace(month=1, day=1)), fy=g(fy))


def concentration(weights: list[float]) -> dict:
    """Herfindahl index -> effective number of holdings."""
    t = sum(weights)
    if not t:
        return dict(hhi=None, effective=None, top=None)
    w = [x / t for x in weights]
    h = sum(x * x for x in w)
    return dict(hhi=round(h, 4), effective=round(1 / h, 1), top=round(max(w) * 100, 1))


def dividends(book: Book, actions) -> list[dict]:
    """Entitlement = quantity held at the close before the ex-date. Announced amounts, before TDS."""
    out = []
    for a in actions:
        if a.kind != "dividend" or not a.amount:
            continue
        q = Z
        for d, x in book.qty_steps.get(a.symbol, []):
            if d < a.ex_date:
                q = x
        if q > 0:
            out.append(dict(symbol=a.symbol, ex_date=a.ex_date, per_share=a.amount, qty=q, amount=r2(D(str(a.amount)) * q), purpose=a.purpose))
    return sorted(out, key=lambda x: x["ex_date"])
