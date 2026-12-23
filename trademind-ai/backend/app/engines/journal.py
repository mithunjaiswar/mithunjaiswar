"""Finds measurable habits in the trade history. States numbers; never guesses feelings."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal as D

import numpy as np

from .charges import r2
from .portfolio import trip_stats

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
s0 = lambda it: sum(it, D(0))  # noqa: E731


def group(trips, key):
    g = defaultdict(list)
    for t in trips:
        if (k := key(t)) is not None:
            g[k].append(t)
    return [dict(key=k, net=r2(s0(x["net"] for x in v))) | {a: b for a, b in trip_stats(v).items() if a in ("count", "win_rate", "expectancy")} for k, v in g.items()]


def analyse(trades, trips, journal=(), capital: D | None = None, book=None) -> dict:
    n = len(trips)
    if n == 0:
        return dict(enough=False, message="Abhi koi band (closed) trade nahi hai. Tradebook import karein, phir analysis dikhega.")
    st = trip_stats(trips)
    net, chg, gross = s0(t["net"] for t in trips), s0(t["charges"] for t in trips), s0(t["gross"] for t in trips)
    days = defaultdict(list)
    for t in trips:
        days[t["sell_date"]].append(t)
    dn = {d: s0(x["net"] for x in v) for d, v in days.items()}
    bd, wd = max(dn, key=dn.get), min(dn, key=dn.get)
    hrs = [t for t in trips if t.get("time")]
    F = []

    def add(key, title, hit, fact, tip, sev=2):
        if hit:
            F.append(dict(key=key, title=title, fact=fact, tip=tip, severity=sev))
    # overtrading: busiest quartile of days vs the rest
    cnt = {d: len(v) for d, v in days.items()}
    if len(cnt) >= 8:
        q = np.percentile(list(cnt.values()), 75)
        busy, calm = [t for d, v in days.items() if cnt[d] > max(q, 2) for t in v], [t for d, v in days.items() if cnt[d] <= max(q, 2) for t in v]
        if len(busy) >= 8 and len(calm) >= 8:
            be, ce = float(s0(t["net"] for t in busy) / len(busy)), float(s0(t["net"] for t in calm) / len(calm))
            add("overtrading", "Overtrading", be < ce and be < 0, f"Jin dino {int(max(q, 2))} se zyada trades band hue, average trade ₹{be:,.0f} raha; baaki dino ₹{ce:,.0f}.",
                "Din ki max trades limit pehle se tay karein.", 3)
    w, l = [t for t in trips if t["net"] > 0], [t for t in trips if t["net"] < 0]
    streak = mx = 0
    after = []
    for a in trips:
        if streak >= 2:
            after.append(a)
        streak = streak + 1 if a["net"] < 0 else 0
        mx = max(mx, streak)
    add("repeated_loss", "Lagatar losses", mx >= 4, f"Sabse lambi loss streak {mx} trades ki thi.", "3 lagatar loss ke baad break lene ka rule banayein.")
    if len(after) >= 6:
        a = float(s0(t["net"] for t in after) / len(after))
        o = float(net / n)
        add("after_loss", "Loss ke baad performance", a < o and a < 0, f"2+ loss ke turant baad wale {len(after)} trades ka average ₹{a:,.0f}; overall average ₹{o:,.0f}.", "Loss ke baad agla trade chhote size mein ya agle din.", 3)
    if len(w) >= 5 and len(l) >= 5:
        hw, hl = float(np.median([t["days"] for t in w])), float(np.median([t["days"] for t in l]))
        add("holding_losers", "Losing position pakde rakhna", hl > hw * 1.5 and hl - hw >= 3, f"Loss wale trades median {hl:.0f} din hold hue, profit wale {hw:.0f} din.", "Entry ke saath hi stop-loss likhein.", 3)
        aw, al = float(st["avg_profit"]), -float(st["avg_loss"])
        add("poor_rr", "Kamzor risk-reward", aw < al, f"Average profit ₹{aw:,.0f}, average loss ₹{al:,.0f}: ratio {aw / al:.2f}. Break-even ke liye {al / (aw + al) * 100:.0f}% win rate chahiye, aapka {st['win_rate']}% hai.",
            "Kam se kam 1.5–2 guna reward wale setups lein.", 3)
        add("early_profit", "Jaldi profit booking", aw < al and hw < hl * .6, f"Profit wale trades {hw:.0f} din mein bech diye gaye jabki loss wale {hl:.0f} din chale.", "Trailing stop use karke profit ko chalne dein.")
    size = [float(t["cost"]) for t in trips]
    if n >= 10:
        med = float(np.median(size))
        big = [t for t in trips if float(t["cost"]) > 2.5 * med]
        bn = float(s0(t["net"] for t in big)) if big else 0
        add("oversize", "Position size zyada", len(big) >= 3 and bn < 0, f"{len(big)} trades aapke normal size (₹{med:,.0f}) se 2.5 guna bade the aur unka net ₹{bn:,.0f} raha.", "Har trade ka size fixed risk % se nikalein (Risk Management page).", 3)
    if capital:
        risky = [t for t in l if -t["net"] > capital * D("0.02")]
        add("high_risk", "Ek trade mein zyada risk", len(risky) >= 1, f"{len(risky)} trades mein capital ka 2% se zyada gaya.", "Per-trade risk 1% ke aas-paas rakhein.", 3)
    if gross > 0 and chg / gross > D("0.25"):
        add("brokerage", "Charges bahut zyada", True, f"Gross profit ₹{gross:,.0f} mein se ₹{chg:,.0f} ({chg / gross * 100:.0f}%) charges mein gaya.", "Kam aur behtar trades; delivery ko tarjeeh.")
    elif gross > 0 > net:
        add("brokerage", "Charges ne profit kha liya", True, f"Gross ₹{gross:,.0f} positive tha, charges ₹{chg:,.0f} ke baad net ₹{net:,.0f}.", "Trade frequency kam karein.", 3)
    # averaging down: a delivery buy below the running average while already holding
    _avg, down, seen = {}, defaultdict(int), {}
    for t in sorted(trades, key=lambda t: (t.date, t.time or "", t.side)):
        q, a = seen.get(t.symbol, (D(0), D(0)))
        if t.side == "BUY":
            if q > 0 and t.price < a * D("0.97"):
                down[t.symbol] += 1
            seen[t.symbol] = (q + t.qty, (a * q + t.price * t.qty) / (q + t.qty))
        else:
            seen[t.symbol] = (max(q - t.qty, D(0)), a)
    tot = sum(down.values())
    add("avg_down", "Baar-baar averaging down", tot >= 4 or any(v >= 3 for v in down.values()), f"{tot} baar average se 3%+ neeche aur khareeda" + (f" (sabse zyada {max(down, key=down.get)}: {max(down.values())} baar)." if down else "."),
        "Girte stock mein add karne ka pehle se likha hua plan rakhein.")
    stops = {j.trade_id for j in journal if j.planned_stop is not None}
    add("no_exit", "Exit plan record nahi", n >= 10 and len(stops) < n * .3, f"{n} trades mein se sirf {len(stops)} ke liye planned stop journal mein likha hai.", "Trade se pehle stop aur target journal mein likhein.", 1)
    bys = sorted(group(trips, lambda t: t["symbol"]), key=lambda x: x["net"])
    strat = sorted(group(trips, lambda t: t["strategy"]), key=lambda x: -x["net"])
    emo = defaultdict(list)
    res = {t["sell_date"]: t for t in trips}
    for j in journal:
        if j.emotion and j.date in dn:
            emo[j.emotion].append(float(dn[j.date]))
    return dict(enough=n >= 20, message=None if n >= 20 else f"Sirf {n} closed trades hain: pattern abhi pakke nahi maane ja sakte.", stats=st, net=r2(net), gross=r2(gross), charges=r2(chg), max_loss_streak=mx,
                best_day=dict(date=bd, net=r2(dn[bd])), worst_day=dict(date=wd, net=r2(dn[wd])), weekday=sorted(group(trips, lambda t: DAYS[t["sell_date"].weekday()]), key=lambda x: DAYS.index(x["key"])),
                hour=sorted(group(hrs, lambda t: t["time"][:2] + ":00"), key=lambda x: x["key"]) if hrs else [], hour_note=None if hrs else "Tradebook mein trade ka time nahi hai, isliye time-wise analysis nahi ho sakta.",
                worst_symbols=[x for x in bys if x["net"] < 0][:8], best_symbols=[x for x in bys[::-1] if x["net"] > 0][:8], strategies=strat,
                kinds=group(trips, lambda t: t["kind"]), findings=sorted(F, key=lambda f: -f["severity"]), emotions=[dict(key=k, days=len(v), avg=round(float(np.mean(v)), 2)) for k, v in emo.items()],
                max_capital_risk=r2(max((-t["net"] for t in l), default=D(0))), capital=capital) | ({} if res else {})


def weekly(trades, trips, today, journal=()) -> dict:
    a = today - timedelta(days=today.weekday())
    cur, prev = [t for t in trips if t["sell_date"] >= a], [t for t in trips if a - timedelta(days=7) <= t["sell_date"] < a]
    base = analyse([t for t in trades if t.date >= today - timedelta(days=90)], [t for t in trips if t["sell_date"] >= today - timedelta(days=90)], journal)
    f = base.get("findings", [])
    return dict(week=str(a), stats=trip_stats(cur), previous=trip_stats(prev), net=r2(s0(t["net"] for t in cur)), prev_net=r2(s0(t["net"] for t in prev)), charges=r2(s0(t["charges"] for t in cur)),
                focus=f[:3], actions=[x["tip"] for x in f[:3]] or ["Is period mein koi badi galti measurable nahi mili. Journal likhte rahein."])
