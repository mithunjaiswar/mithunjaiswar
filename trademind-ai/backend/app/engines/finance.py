"""Personal-finance calculators. Rates are percent per year; money is Decimal."""
from decimal import ROUND_HALF_UP, Decimal as D

P2 = D("0.01")
q = lambda x: D(x).quantize(P2, ROUND_HALF_UP)  # noqa: E731
d = lambda x: D(str(x or 0))  # noqa: E731


def _pos(**kw):
    for k, v in kw.items():
        if d(v) < 0:
            raise ValueError(f"{k} negative nahi ho sakta")


def compound(principal, rate, years, freq=1):
    _pos(principal=principal, years=years)
    p, m = d(principal), int(freq)
    fv = p * (1 + d(rate) / 100 / m) ** (m * d(years))
    return dict(value=q(fv), interest=q(fv - p),
                series=[dict(year=y, value=q(p * (1 + d(rate) / 100 / m) ** (m * y))) for y in range(int(d(years)) + 1)])


def sip(monthly, rate, years, step_up=0):
    """Instalment at the start of each month; monthly rate = annual/12 (the usual SIP-calculator convention)."""
    _pos(monthly=monthly, years=years)
    i, amt, val, inv, series = d(rate) / 1200, d(monthly), D(0), D(0), [dict(year=0, invested=D(0), value=D(0))]
    for m in range(1, int(d(years) * 12) + 1):
        val = (val + amt) * (1 + i)
        inv += amt
        if m % 12 == 0:
            series.append(dict(year=m // 12, invested=q(inv), value=q(val)))
            amt *= 1 + d(step_up) / 100
    return dict(value=q(val), invested=q(inv), gain=q(val - inv), series=series)


def emi(principal, rate, months):
    n, p, i = int(months), d(principal), d(rate) / 1200
    if n <= 0 or p <= 0:
        raise ValueError("Loan amount aur months 0 se zyada hone chahiye")
    e = p / n if i == 0 else p * i * (1 + i) ** n / ((1 + i) ** n - 1)
    return dict(emi=q(e), total=q(e * n), interest=q(e * n - p))


def amortise(principal, rate, emi_amt, extra=0, lump=0, lump_month=1):
    bal, i, n, tot, series = d(principal), d(rate) / 1200, 0, D(0), []
    pay = d(emi_amt) + d(extra)
    if pay <= bal * i:
        raise ValueError("EMI byaaj se kam hai: loan kabhi khatam nahi hoga")
    while bal > P2 and n < 1200:
        n += 1
        it = bal * i
        bal = bal + it - min(pay, bal + it)
        tot += it
        if n == int(lump_month):
            bal = max(D(0), bal - d(lump))
        if n % 12 == 0 or bal <= P2:
            series.append(dict(month=n, balance=q(bal)))
    return dict(months=n, interest=q(tot), series=series)


def prepayment(principal, rate, months, extra=0, lump=0, lump_month=1):
    e = emi(principal, rate, months)["emi"]
    a, b = amortise(principal, rate, e), amortise(principal, rate, e, extra, lump, lump_month)
    return dict(emi=e, base=a, with_prepay=b, months_saved=a["months"] - b["months"], interest_saved=q(a["interest"] - b["interest"]))


def inflation(amount, rate, years):
    k = (1 + d(rate) / 100) ** d(years)
    return dict(future_cost=q(d(amount) * k), todays_value=q(d(amount) / k))


def needed_sip(target, rate, years, saved=0):
    n, i = int(d(years) * 12), d(rate) / 1200
    if n <= 0:
        raise ValueError("Years 0 se zyada hone chahiye")
    gap = d(target) - d(saved) * (1 + i) ** n
    if gap <= 0:
        return dict(monthly=D("0.00"), covered=True, gap=D("0.00"))
    fac = D(n) if i == 0 else ((1 + i) ** n - 1) / i * (1 + i)
    return dict(monthly=q(gap / fac), covered=False, gap=q(gap))


def retirement(age, retire_age, life, monthly_expense, inflation_rate, pre_return, post_return, saved=0):
    ys, yr = d(retire_age) - d(age), d(life) - d(retire_age)
    if ys <= 0 or yr <= 0:
        raise ValueError("Retirement age current age se zyada aur life expectancy retirement se zyada honi chahiye")
    exp = d(monthly_expense) * (1 + d(inflation_rate) / 100) ** ys
    real = (1 + d(post_return) / 100) / (1 + d(inflation_rate) / 100) - 1
    corpus = exp * 12 * yr if abs(real) < D("1e-9") else exp * 12 * (1 - (1 + real) ** -yr) / real * (1 + real)
    s = needed_sip(corpus, pre_return, ys, saved)
    return dict(monthly_expense_then=q(exp), corpus=q(corpus), monthly_sip=s["monthly"], covered=s["covered"])


def emergency(monthly_essential, months, current=0):
    t = d(monthly_essential) * d(months)
    return dict(target=q(t), gap=q(max(D(0), t - d(current))),
                covered_months=q(d(current) / d(monthly_essential)) if d(monthly_essential) else None)


def projection(net_worth, monthly_saving, years, low, mid, high):
    out = {}
    for k, r in (("low", low), ("mid", mid), ("high", high)):
        v, i, s = d(net_worth), d(r) / 1200, [q(d(net_worth))]
        for m in range(1, int(d(years)) * 12 + 1):
            v = v * (1 + i) + d(monthly_saving)
            if m % 12 == 0:
                s.append(q(v))
        out[k] = s
    return out


def position_size(capital, entry, stop, max_loss, target=None, charges_pct=0.25, slippage_pct=0.1, max_position_pct=100):
    """Quantity whose loss at the stop, including charges and slippage, stays within max_loss. Never uses leverage."""
    cap, e, s, ml = d(capital), d(entry), d(stop), d(max_loss)
    if min(cap, e, s, ml) <= 0:
        raise ValueError("Capital, entry, stop aur max loss 0 se zyada hone chahiye")
    if e == s:
        raise ValueError("Entry aur stop-loss alag hone chahiye")
    side = 1 if e > s else -1
    cost = e * (d(charges_pct) + d(slippage_pct)) / 100
    per = abs(e - s) + cost
    by_risk = int(ml / per)
    by_cap = int(cap * d(max_position_pct) / 100 / e)
    n = min(by_risk, by_cap)
    out = dict(side="long" if side > 0 else "short", qty=n, capital_required=q(n * e), risk_per_share=q(per), est_loss=q(n * per),
               loss_pct_capital=q(n * per / cap * 100), limited_by="risk" if by_risk <= by_cap else "capital",
               gap_loss_5pct=q(n * (abs(e - s) + s * D("0.05") + cost)), reward=None, rr=None, warnings=[])
    if target:
        t = d(target)
        if (t - e) * side <= 0:
            raise ValueError("Target entry ke sahi taraf hona chahiye")
        rw = abs(t - e) - cost
        out |= dict(reward=q(n * rw), rr=q(rw / per))
        if out["rr"] < D("1.5"):
            out["warnings"].append("Risk-reward 1.5 se kam hai: jeetne ki dar bahut zyada honi padegi.")
    if n == 0:
        out["warnings"].append("Itne risk mein 1 share bhi fit nahi hota.")
    if out["loss_pct_capital"] > 2:
        out["warnings"].append("Ek trade mein capital ka 2% se zyada risk hai.")
    if abs(e - s) / e < D("0.005"):
        out["warnings"].append("Stop-loss entry ke bahut paas hai: normal utaar-chadhaav mein hi hit ho sakta hai.")
    out["warnings"].append("Gap risk: stock agar stop ke neeche khule to asli loss zyada hoga (5% gap ka estimate diya hai).")
    return out
