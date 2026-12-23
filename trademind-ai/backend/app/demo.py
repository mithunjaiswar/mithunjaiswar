"""Demo space: a made-up person trading at real historical NSE prices. Lives in space='demo' and never touches real data."""
import hashlib
import random
from datetime import timedelta
from decimal import Decimal as D

from sqlalchemy import select

from .engines import paper
from .engines.charges import r2
from .market import store
from .models import SCOPED, Alert, BrokerConn, CashFlow, FinanceItem, FinanceTxn, Goal, Journal, MFHolding, MFNav, PaperAccount, Trade, Watch

LONG = ["RELIANCE", "HDFCBANK", "INFY", "ITC", "SUNPHARMA", "LT", "BHARTIARTL"]
SWING = ["TATASTEEL", "SBIN", "MARUTI", "HINDALCO", "WIPRO", "ICICIBANK", "BEL", "TITAN", "COALINDIA", "AXISBANK"]


def seed(ctx):
    if ctx.space != "demo":
        raise ValueError("Demo data sirf demo space mein banega")
    db, rng = ctx.db, random.Random(42)
    cal = list(store.index_history(db).index)
    if len(cal) < 300:
        raise ValueError("Demo ke liye pehle market data (kam se kam 300 sessions) download hone dein")
    for m in [*SCOPED, PaperAccount, BrokerConn]:
        ctx.wipe(m)
    db.commit()
    base = dict(user_id=ctx.user.id, space="demo")
    start = max(0, len(cal) - 420)
    n = 0

    def tr(sym, side, qty, i, strat=None):
        nonlocal n
        h = store.raw_history(db, sym)
        if cal[i] not in h.index:
            return None
        b = h.loc[cal[i]]
        px = r2(D(str(b.low)) + (D(str(b.high)) - D(str(b.low))) * D(str(round(rng.uniform(.3, .7), 2))))
        n += 1
        t = Trade(**base, symbol=sym, side=side, qty=D(qty), price=px, date=cal[i].date(), time=f"{rng.choice([9, 10, 11, 13, 14, 15]):02d}:{rng.randint(16, 29):02d}:00", strategy=strat, source="demo", dedupe=hashlib.sha256(f"demo{n}".encode()).hexdigest())
        db.add(t)
        return px
    db.add(CashFlow(**base, date=cal[start].date(), kind="deposit", amount=D(1000000), note="Demo opening deposit"))
    db.add(CashFlow(**base, date=cal[start + 150].date(), kind="deposit", amount=D(150000), note="Demo top-up"))
    db.add(CashFlow(**base, date=cal[-70].date(), kind="withdrawal", amount=D(40000), note="Demo withdrawal"))
    for k, s in enumerate(LONG):
        h = store.raw_history(db, s)
        if len(h):
            i = start + 3 + k * 9
            if cal[i] in h.index:
                tr(s, "BUY", max(1, int(55000 / h.loc[cal[i]].close)), i, "Long term")
    i = start + 40
    while i < len(cal) - 14:
        s = rng.choice(SWING)
        h = store.raw_history(db, s)
        j = i + rng.choice([0, 2, 4, 6, 9, 14, 22])
        if cal[i] in h.index and j < len(cal) and cal[j] in h.index:
            amt, strat = rng.choice([25000, 30000, 35000, 90000]), rng.choice(["Breakout", "Pullback", None])
            q = max(1, int(amt / h.loc[cal[i]].close))
            if tr(s, "BUY", q, i, strat):
                tr(s, "SELL", q, j, strat)
        i += rng.choice([2, 3, 4, 6])
    t = cal[-1].date()
    for kind, cat, nm, am, emi, rate in [("asset", "Bank balance", "Savings account", 185000, None, None), ("asset", "Emergency fund", "Emergency FD", 210000, None, None), ("asset", "Gold", "Gold jewellery (purchase value)", 160000, None, None), ("asset", "Fixed deposit", "Bank FD", 250000, None, 7),
                                          ("liability", "Home/other loan", "Vehicle loan", 320000, 9800, 9.5), ("liability", "Credit card dues", "Credit card", 18500, None, None)]:
        db.add(FinanceItem(**base, kind=kind, category=cat, name=f"Demo: {nm}", amount=D(am), emi=emi, rate=rate, as_of=t))
    for m in range(8):
        d0 = (t.replace(day=1) - timedelta(days=30 * m)).replace(day=1)
        for k, (kind, cat, am, es) in enumerate([("income", "Salary", 95000, False), ("expense", "Rent", 22000, True), ("expense", "Food", 9000 + rng.randint(-1500, 2500), True), ("expense", "Utilities", 4200 + rng.randint(-500, 800), True), ("expense", "EMI / Loan", 9800, True), ("expense", "Shopping", 5000 + rng.randint(-3000, 9000), False), ("expense", "Travel & fuel", 4500 + rng.randint(-1000, 2500), False)]):
            db.add(FinanceTxn(**base, date=d0 + timedelta(days=min(k * 3, 27)), kind=kind, category=cat, amount=D(am), note="Demo entry", essential=es, dedupe=f"demo-{m}-{k}"))
    db.add(Goal(**base, name="Demo: Ghar ka down payment", target=D(1500000), saved=D(300000), target_date=t.replace(year=t.year + 5, day=1)))
    for s in ("TCS", "HAL", "TITAN", "BAJFINANCE"):
        db.add(Watch(**base, symbol=s))
    if mf := db.scalar(select(MFNav).where(MFNav.code == "122639")):
        db.add(MFHolding(**base, code=mf.code, name=mf.name, units=D("950.123"), invested=D(72000)))
    db.add(Alert(**base, kind="portfolio_loss", threshold=2))
    db.add(Alert(**base, kind="concentration", threshold=25))
    db.add(Journal(**base, date=cal[-12].date(), symbol="SBIN", title="Demo note", notes="Breakout ke baad entry li, volume confirm tha.", emotion="Confident", planned_stop=None))
    db.commit()
    for nm, key, prm in (("Demo: Trend following", "trend", {}), ("Demo: Breakout", "breakout", {})):
        a = PaperAccount(**base, name=nm, capital=D(500000), cash=D(500000), strategy=dict(key=key, params=prm, universe=dict(size=50)), controls={}, state={}, started=cal[-120].date(), replay=True)
        db.add(a)
        db.commit()
        paper.advance(db, a)
