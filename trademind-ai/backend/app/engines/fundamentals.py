"""Company fundamentals: ratios, sector-aware assessments, risk classification and the Real Value Analyzer.

Inputs are the reported figures in the `fundamentals` table (user import, or the opt-in feed). Anything absent stays
None and lowers coverage; nothing is filled in.
"""
from collections import defaultdict
from datetime import date

import numpy as np
from sqlalchemy import select

from ..market import store
from ..models import CorpAction, Fundamental, Instrument, News
from . import indicators as I

FIELDS = {
    "revenue": "Revenue", "net_income": "Net profit", "ebit": "EBIT", "ebitda": "EBITDA", "interest": "Interest expense",
    "eps": "EPS", "total_debt": "Total debt", "equity": "Shareholders' equity", "total_assets": "Total assets",
    "current_liabilities": "Current liabilities", "current_assets": "Current assets", "cash": "Cash & equivalents",
    "ocf": "Operating cash flow", "capex": "Capex", "fcf": "Free cash flow", "shares": "Shares outstanding",
    "promoter_pct": "Promoter holding %", "pledge_pct": "Promoter pledge %", "fii_pct": "FII holding %", "dii_pct": "DII holding %",
    "gnpa_pct": "Gross NPA %", "nnpa_pct": "Net NPA %", "car_pct": "Capital adequacy %", "nim_pct": "Net interest margin %",
    "solvency": "Solvency ratio", "combined_ratio": "Combined ratio %",
}
YH = {"annualTotalRevenue": "revenue", "annualNetIncome": "net_income", "annualEBIT": "ebit", "annualEBITDA": "ebitda",
      "annualInterestExpense": "interest", "annualDilutedEPS": "eps", "annualTotalDebt": "total_debt",
      "annualStockholdersEquity": "equity", "annualTotalAssets": "total_assets", "annualCurrentLiabilities": "current_liabilities",
      "annualCurrentAssets": "current_assets", "annualCashAndCashEquivalents": "cash", "annualOperatingCashFlow": "ocf",
      "annualCapitalExpenditure": "capex", "annualFreeCashFlow": "fcf", "annualOrdinarySharesNumber": "shares",
      "quarterlyTotalRevenue": "revenue", "quarterlyNetIncome": "net_income", "quarterlyEBIT": "ebit", "quarterlyDilutedEPS": "eps",
      "quarterlyEBITDA": "ebitda"}


def fetch_yahoo(symbol: str) -> list[dict]:
    """Opt-in, unofficial. Values are stored with their source name so the UI can say where they came from."""
    import time

    import httpx

    from ..market.live import UA
    now = int(time.time())
    r = httpx.get(f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{symbol}.NS",
                  params={"symbol": f"{symbol}.NS", "type": ",".join(YH), "period1": now - 6 * 366 * 86400, "period2": now}, headers=UA, timeout=20)
    r.raise_for_status()
    return parse_yahoo(symbol, r.json())


def parse_yahoo(symbol, js) -> list[dict]:
    out = []
    for res in js["timeseries"]["result"]:
        k = res["meta"]["type"][0]
        for v in res.get(k) or []:
            if v and k in YH and v.get("currencyCode", "INR") == "INR":
                out.append(dict(symbol=symbol, period="A" if k.startswith("annual") else "Q", period_end=date.fromisoformat(v["asOfDate"]),
                                field=YH[k], value=float(v["reportedValue"]["raw"]), source="Yahoo Finance (unofficial)"))
    return out


def load(db, symbol):
    a, q, p, src = defaultdict(dict), defaultdict(dict), {}, set()
    for f in db.scalars(select(Fundamental).where(Fundamental.symbol == symbol).order_by(Fundamental.period_end)):
        src.add(f.source)
        if f.period == "P":
            p[f.field] = f.value
        else:
            (a if f.period == "A" else q)[f.period_end][f.field] = f.value
    return dict(a), dict(q), p, sorted(src)


def sector_type(industry, name="") -> str:
    n = (name or "").lower()
    if industry == "Financial Services":
        if "insurance" in n or "assurance" in n:
            return "insurance"
        return "bank" if "bank" in n else "finance"
    return "industrial"


def div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def cagr(vals):
    v = [x for x in vals if x is not None]
    return ((v[-1] / v[0]) ** (1 / (len(v) - 1)) - 1) * 100 if len(v) >= 3 and v[0] > 0 and v[-1] > 0 else None


def metrics(ins, annual, quarterly, point, price=None) -> dict:
    ys = sorted(annual)
    L, _Pv = (annual[ys[-1]] if ys else {}), (annual[ys[-2]] if len(ys) > 1 else {})
    qs = sorted(quarterly)
    ttm = lambda k: sum(quarterly[x][k] for x in qs[-4:]) if len(qs) >= 4 and all(k in quarterly[x] for x in qs[-4:]) \
        and (qs[-1] - qs[-4]).days < 300 else None  # noqa: E731
    ni, rev = ttm("net_income"), ttm("revenue")
    basis = "TTM" if ni is not None else "last annual"
    ni = ni if ni is not None else L.get("net_income")
    rev = rev if rev is not None else L.get("revenue")
    mc = ins.mcap if ins else None
    eq, debt, ebit = L.get("equity"), L.get("total_debt"), L.get("ebit")
    fcf = L.get("fcf") if L.get("fcf") is not None else (L["ocf"] + L["capex"] if "ocf" in L and "capex" in L else None)
    ce = L["total_assets"] - L["current_liabilities"] if "total_assets" in L and "current_liabilities" in L else None
    pe = div(mc, ni) if ni and ni > 0 else None
    pg = cagr([annual[y].get("net_income") for y in ys])
    yoy = lambda k: (quarterly[qs[-1]][k] / quarterly[m][k] - 1) * 100 if qs and (m := next((x for x in qs if 350 <= (qs[-1] - x).days <= 380), None)) \
        and k in quarterly[qs[-1]] and quarterly[m].get(k, 0) > 0 else None  # noqa: E731
    pct = lambda x: x * 100 if x is not None else None  # noqa: E731
    m = dict(mcap=mc, revenue=rev, net_income=ni, basis=basis, pe=pe, pb=div(mc, eq) if eq and eq > 0 else None,
             peg=div(pe, pg) if pe and pg and pg > 0 else None, roe=pct(div(L.get("net_income"), eq)) if eq and eq > 0 else None,
             roce=pct(div(ebit, ce)) if ce and ce > 0 else None, roa=pct(div(L.get("net_income"), L.get("total_assets"))),
             debt_equity=div(debt, eq) if eq and eq > 0 else None,
             interest_coverage=div(ebit, L.get("interest")) if L.get("interest") else None,
             op_margin=pct(div(L.get("ebitda", ebit), L.get("revenue"))), net_margin=pct(div(L.get("net_income"), L.get("revenue"))),
             net_debt=(debt - (L.get("cash") or 0)) if debt is not None else None, fcf=fcf, fcf_yield=pct(div(fcf, mc)), cash=L.get("cash"), ocf=L.get("ocf"), cash_conversion=div(L.get("ocf"), L.get("net_income")) if (L.get("net_income") or 0) > 0 else None,
             current_ratio=div(L.get("current_assets"), L.get("current_liabilities")), eps=L.get("eps"),
             revenue_cagr=cagr([annual[y].get("revenue") for y in ys]), profit_cagr=pg, revenue_yoy_q=yoy("revenue"), profit_yoy_q=yoy("net_income"),
             equity_ratio=pct(div(eq, L.get("total_assets"))), years=len(ys), last_annual=str(ys[-1]) if ys else None, last_quarter=str(qs[-1]) if qs else None)
    m["profit_positive_years"] = sum((annual[y].get("net_income") or 0) > 0 for y in ys if "net_income" in annual[y]) if ys else None
    return m | {k: v for k, v in point.items()}


# (metric, label, bad value -> 0 points, good value -> 100 points)
SCORES = {
    "industrial": {
        "Financial strength": [("debt_equity", "Debt/Equity", 2, 0.2), ("interest_coverage", "Interest coverage", 1.5, 8), ("current_ratio", "Current ratio", .8, 1.8)],
        "Growth": [("revenue_cagr", "Revenue CAGR %", 0, 18), ("profit_cagr", "Profit CAGR %", 0, 20), ("profit_yoy_q", "Quarterly profit YoY %", -10, 20)],
        "Valuation": [("pe", "P/E", 60, 12), ("pb", "P/B", 10, 1.5), ("fcf_yield", "FCF yield %", 0, 6), ("peg", "PEG", 3, .8)],
        "Profitability": [("roe", "ROE %", 5, 22), ("roce", "ROCE %", 6, 24), ("op_margin", "Operating margin %", 5, 25)],
        "Debt risk": [("debt_equity", "Debt/Equity", 2, 0.2), ("interest_coverage", "Interest coverage", 1.5, 8)],
        "Governance risk": [("pledge_pct", "Promoter pledge %", 30, 0), ("promoter_pct", "Promoter holding %", 20, 55)],
        "Liquidity": [("current_ratio", "Current ratio", .8, 1.8), ("turnover_cr", "Daily traded value ₹Cr", .5, 25)],
        "Earnings quality": [("cash_conversion", "Operating cash / profit", .4, 1.1), ("profit_positive_years", "Profitable years", 1, 4)],
    }}
SCORES["bank"] = SCORES["industrial"] | {
    "Financial strength": [("car_pct", "Capital adequacy %", 11, 18), ("equity_ratio", "Equity / assets %", 5, 13)],
    "Valuation": [("pe", "P/E", 30, 8), ("pb", "P/B", 4, 1)],
    "Profitability": [("roe", "ROE %", 5, 17), ("roa", "ROA %", .3, 1.8), ("nim_pct", "NIM %", 2, 4.5)],
    "Debt risk": [("nnpa_pct", "Net NPA %", 3, .3), ("gnpa_pct", "Gross NPA %", 8, 1.5)],
    "Liquidity": [("turnover_cr", "Daily traded value ₹Cr", .5, 25)],
    "Earnings quality": [("profit_positive_years", "Profitable years", 1, 4), ("nnpa_pct", "Net NPA %", 3, .3)]}
SCORES["finance"] = SCORES["bank"] | {"Financial strength": [("car_pct", "Capital adequacy %", 15, 25), ("equity_ratio", "Equity / assets %", 8, 25)]}
SCORES["insurance"] = SCORES["bank"] | {
    "Financial strength": [("solvency", "Solvency ratio", 1.5, 2.2)], "Profitability": [("roe", "ROE %", 5, 17), ("combined_ratio", "Combined ratio %", 115, 98)],
    "Debt risk": [("debt_equity", "Debt/Equity", 1, .1)], "Earnings quality": [("profit_positive_years", "Profitable years", 1, 4)]}


def assess(m, stype) -> dict:
    out = {}
    for name, items in SCORES[stype].items():
        parts = []
        for k, lab, bad, good in items:
            v = m.get(k)
            parts.append(dict(metric=lab, value=round(v, 2) if v is not None else None, bad=bad, good=good,
                              points=round(float(np.clip((v - bad) / (good - bad), 0, 1) * 100)) if v is not None else None))
        have = [p["points"] for p in parts if p["points"] is not None]
        s = round(sum(have) / len(have)) if have else None
        out[name] = dict(score=s, coverage=f"{len(have)}/{len(parts)}", parts=parts,
                         label="Data nahi hai" if s is None else "Strong" if s >= 70 else "Theek" if s >= 45 else "Weak",
                         logic="Har metric ko 'bad' (0) aur 'good' (100) ke beech linear score, phir available metrics ka average.")
    return out


RISK_WEIGHTS = {"volatility": 1.5, "drawdown": 1.2, "liquidity": 1.3, "market (beta)": .8, "event/gap": .7, "sector": .4, "debt": 1.4,
                "earnings instability": 1.2, "governance/pledge": 1.2, "valuation": .8, "regulatory": .8}


def price_risk(df, bench=None) -> dict:
    """Risk facts that need only price history."""
    r = df.close.pct_change(fill_method=None).dropna()
    y = r.tail(250)
    dd = I.drawdown(df.close.tail(750))
    out = dict(vol=float(y.std() * np.sqrt(252) * 100), max_dd=float(dd.min() * 100), cur_dd=float(dd.iloc[-1] * 100),
               turnover_cr=float(df.turnover.tail(60).median() / 1e7), gaps=int((df.open / df.close.shift() - 1).tail(250).abs().gt(.05).sum()), beta=None)
    if bench is not None:
        b = bench.pct_change(fill_method=None).reindex(y.index)
        ok = b.notna()
        if ok.sum() > 100 and b[ok].var() > 0:
            out["beta"] = float(np.cov(y[ok], b[ok])[0, 1] / b[ok].var())
    return out


def risk_class(pr: dict, m: dict | None, stype="industrial", reg_news=0, sector_vol=None) -> dict:
    m = m or {}
    sc = lambda v, lo, hi: None if v is None else float(np.clip((v - lo) / (hi - lo), 0, 1) * 100)  # noqa: E731
    items = [
        ("volatility", sc(pr["vol"], 15, 60), f"Saalana utaar-chadhaav {pr['vol']:.0f}%"),
        ("drawdown", sc(-pr["max_dd"], 15, 65), f"3 saal mein peak se sabse badi girawat {pr['max_dd']:.0f}%"),
        ("liquidity", sc(-np.log10(max(pr["turnover_cr"], .01)), -1.7, .5), f"Roz ka median turnover ₹{pr['turnover_cr']:.1f} Cr"),
        ("market (beta)", sc(pr["beta"], .6, 1.8), f"Beta {pr['beta']:.2f}: NIFTY 1% hile to ye lagbhag itna % hilta hai" if pr["beta"] is not None else ""),
        ("event/gap", sc(pr["gaps"], 0, 8), f"1 saal mein {pr['gaps']} baar 5%+ gap opening"),
        ("sector", sc(sector_vol, 14, 32), f"Sector index volatility {sector_vol:.0f}%" if sector_vol is not None else ""),
        ("debt", sc(m.get("debt_equity"), .3, 2) if stype == "industrial" else sc(m.get("nnpa_pct"), .3, 3),
         (f"Debt/Equity {m['debt_equity']:.2f}" if stype == "industrial" and m.get("debt_equity") is not None else f"Net NPA {m['nnpa_pct']}%" if m.get("nnpa_pct") is not None else "")),
        ("earnings instability", None if not m.get("years") or m["years"] < 3 else 100 * (1 - (m["profit_positive_years"] or 0) / m["years"]) if (m["profit_positive_years"] or 0) < m["years"] else sc(-(m.get("profit_cagr") or 0), -10, 15),
         f"{m.get('profit_positive_years')}/{m.get('years')} saal profitable"),
        ("governance/pledge", sc(m.get("pledge_pct"), 0, 40), f"Promoter pledge {m.get('pledge_pct')}%"),
        ("valuation", sc(m.get("pe"), 25, 90), f"P/E {m['pe']:.0f}" if m.get("pe") else ""),
        ("regulatory", min(100.0, reg_news * 40.0) if reg_news else None, f"Haal mein {reg_news} regulatory/legal announcement"),
    ]
    factors = [dict(name=n, score=None if s is None else round(s), text=t if s is not None else "Data available nahi", weight=RISK_WEIGHTS[n]) for n, s, t in items]
    have = [x for x in factors if x["score"] is not None]
    cov = sum(x["weight"] for x in have) / sum(RISK_WEIGHTS.values())
    if len(have) < 4:
        return dict(category="Insufficient information", score=None, coverage=round(cov * 100), factors=factors, why="Data kam hai.")
    s = sum(x["score"] * x["weight"] for x in have) / sum(x["weight"] for x in have)
    worst = max(x["score"] for x in have if x["weight"] >= 1.2)
    if worst >= 95:
        s = max(s, 55)            # one extreme risk must not be averaged away
    cat = "Comparatively lower risk" if s < 28 else "Moderate risk" if s < 50 else "High risk" if s < 70 else "Very high risk"
    top = sorted(have, key=lambda x: -x["score"] * x["weight"])
    why = "Risk badhane wale: " + "; ".join(x["text"] for x in top[:3]) + ". Risk ghatane wale: " + "; ".join(x["text"] for x in top[::-1][:2]) + "."
    note = "" if m.get("years") else " Company ke financials available nahi, isliye ye sirf price-based risk hai."
    return dict(category=cat, score=round(s), coverage=round(cov * 100), factors=factors, why=why + note,
                note="Ye relative classification hai. Koi bhi stock risk-free nahi hota.")


# ---------- Real Value Analyzer ----------
def dcf(fcf, growth, discount, terminal, years, net_debt, shares) -> float | None:
    """Per-share value from a two-stage DCF. None when the inputs cannot support one."""
    if not fcf or fcf <= 0 or not shares or discount <= terminal:
        return None
    pv, cf = 0.0, fcf
    for y in range(1, years + 1):
        cf *= 1 + growth / 100
        pv += cf / (1 + discount / 100) ** y
    tv = cf * (1 + terminal / 100) / ((discount - terminal) / 100)
    return (pv + tv / (1 + discount / 100) ** years - (net_debt or 0)) / shares


def pe_value(eps, growth, years, exit_pe, discount) -> float | None:
    if not eps or eps <= 0:
        return None
    return eps * (1 + growth / 100) ** years * exit_pe / (1 + discount / 100) ** years


def scenarios(m, price, stype, over=None) -> dict:
    o = over or {}
    shares = m["mcap"] / price if m.get("mcap") and price else None
    g0 = m.get("profit_cagr") if m.get("profit_cagr") is not None else m.get("revenue_cagr")
    base_g = float(np.clip(g0 if g0 is not None else 8, 2, 18))
    disc = float(o.get("discount", 13))
    term = float(o.get("terminal", 5))
    yrs = int(o.get("years", 7))
    eps = m["net_income"] / shares if m.get("net_income") and shares else None
    pe0 = float(np.clip(m["pe"], 8, 40)) if m.get("pe") else 15.0
    use_dcf = stype == "industrial" and (m.get("fcf") or 0) > 0 and shares is not None
    nd = None
    cases = {}
    for k, dg, kp in (("bear", -6, .65), ("base", 0, .9), ("bull", 4, 1.1)):
        g = float(o.get(f"growth_{k}", base_g + dg))
        xp = float(o.get(f"exit_pe_{k}", round(pe0 * kp, 1)))
        nd = m.get("net_debt")
        v1 = dcf(m.get("fcf"), g, disc, term, yrs, nd, shares) if use_dcf else None
        v2 = pe_value(eps, g, yrs, xp, disc)
        vs = [v for v in (v1, v2) if v and v > 0]
        val = sum(vs) / len(vs) if vs else None
        cases[k] = dict(growth=round(g, 1), exit_pe=xp, dcf=v1, pe_based=v2, value=val, vs_price=(val / price - 1) * 100 if val else None)
    sens = None
    if eps and eps > 0:
        gs, ds = [base_g - 6, base_g - 3, base_g, base_g + 3, base_g + 6], [disc - 2, disc - 1, disc, disc + 1, disc + 2]
        sens = dict(growth=[round(x, 1) for x in gs], discount=ds,
                    values=[[round(((dcf(m.get("fcf"), g, dd, term, yrs, nd, shares) if use_dcf else None) or pe_value(eps, g, yrs, pe0 * .9, dd)), 2) for g in gs] for dd in ds])
    return dict(cases=cases, sensitivity=sens, assumptions=dict(discount=disc, terminal=term, years=yrs, base_growth=round(base_g, 1),
                                                                 growth_source="Historical profit CAGR (2–18% ke beech cap)" if g0 is not None else "Default 8% (history nahi)"),
                method=("DCF (FCF based) aur exit-P/E ka average" if use_dcf else "Exit-P/E method" + (" (financial company par FCF DCF laagu nahi hota)" if stype != "industrial" else " (FCF positive/available nahi)")),
                available=cases["base"]["value"] is not None)


def real_value(df, m, stype, sector_ret=None, neg_news=0, price=None) -> dict:
    c = df.close
    price = price or float(c.iloc[-1])
    hi52, lo52, hi_all = float(df.high.tail(250).max()), float(df.low.tail(250).min()), float(df.high.max())
    fall = (price / hi52 - 1) * 100
    r1y = (price / float(c.iloc[-250]) - 1) * 100 if len(c) > 250 else None
    e200 = I.ema(c, 200).iloc[-1]
    has = bool(m and m.get("years", 0) >= 2 and m.get("net_income") is not None)
    ev_for, ev_against, _checks = [], [], []
    if has:
        g, qg = m.get("profit_cagr"), m.get("profit_yoy_q")
        deterio = (m["net_income"] <= 0) + ((g or 0) < -5) + ((qg if qg is not None else 0) < -15) + ((m.get("revenue_cagr") or 0) < -2)
        healthy = (m["net_income"] > 0) + ((g or 0) > 8) + ((qg if qg is not None else 0) > 0) + ((m.get("roe") or 0) > 13)
        weak_bs = stype == "industrial" and ((m.get("debt_equity") or 0) > 1.5 or (m.get("interest_coverage") or 99) < 2)
        badcash = stype == "industrial" and m.get("cash_conversion") is not None and m["cash_conversion"] < .5
        cheap = bool(m.get("pe") and m["pe"] < 18) or bool(m.get("pb") and m["pb"] < 1.5)
        for ok, a, b in (((g or 0) > 5, f"Profit CAGR {g:.0f}%" if g is not None else None, f"Profit CAGR sirf {g:.0f}%" if g is not None else None),
                         ((qg or 0) > 0, f"Latest quarter profit YoY {qg:+.0f}%" if qg is not None else None, f"Latest quarter profit YoY {qg:+.0f}%" if qg is not None else None),
                         (not weak_bs, "Debt kaabu mein" if m.get("debt_equity") is not None else None, "Debt bojh zyada hai"),
                         (not badcash, "Profit cash mein badal raha hai" if m.get("cash_conversion") is not None else None, "Profit ke mukable cash kam aa raha hai")):
            if (t := a if ok else b):
                (ev_for if ok else ev_against).append(t)
    if sector_ret is not None and r1y is not None:
        rel = r1y - sector_ret
        (ev_for if rel > -5 else ev_against).append(f"1 saal return {r1y:+.0f}% vs sector {sector_ret:+.0f}%: " + ("girawat sector-wide hai" if fall < -15 and rel > -5 else "sector se behtar/barabar" if rel > -5 else "company-specific kamzori"))
    if neg_news:
        ev_against.append(f"Haal mein {neg_news} negative official announcement")
    (ev_for if price > e200 else ev_against).append(f"Price 200 EMA ke {'upar' if price > e200 else 'neeche'}")
    if not has:
        v, why = "Insufficient data", "Company ke financials (profit, debt, cash flow) available nahi hain. Sirf price girne se stock 'sasta' nahi hota. Fundamentals import karein ya Settings mein data feed on karein."
    elif deterio >= 2 and cheap:
        v, why = "Value trap", "Valuation sasta dikhta hai lekin business kamzor ho raha hai. Aise mein 'sasta' aur sasta ho sakta hai."
    elif deterio >= 2:
        v, why = "Structural business decline", "Profit/revenue mein lagatar kamzori hai: ye sirf price correction nahi lagta."
    elif weak_bs or m["net_income"] <= 0:
        v, why = "Speculative opportunity", "Balance sheet ya profit kamzor hai: recovery hui to fayda, warna bada nuksaan."
    elif fall < -15 and healthy >= 3 and cheap:
        v, why = "Potential undervaluation", "Price gira hai lekin profit, growth aur valuation theek dikhte hain. Phir bhi wajah verify karein."
    elif fall < -10 and healthy >= 2:
        v, why = "Temporary correction", "Price gira hai par business metrics abhi theek hain; valuation bahut sasta nahi kaha ja sakta."
    else:
        v, why = "No clear undervaluation", "Na badi girawat hai, na valuation saaf taur par sasta."
    fallmore = ["Agar agle results kamzor aaye to market profit estimate aur P/E dono ghata sakta hai (double hit).",
                "Bade investors dheere-dheere bechte hain: bikwali mahino chal sakti hai.",
                "NIFTY ya sector girne par achhi company bhi girti hai.",
                "Trend neeche ho to naye 52-week low ke baad bhi aur low bante hain."]
    return dict(verdict=v, why=why, price=price, high52=hi52, low52=lo52, high_all=hi_all, from_high=round(fall, 1), above_low=round((price / lo52 - 1) * 100, 1),
                return_1y=r1y, sector_return_1y=sector_ret, evidence_for=ev_for, evidence_against=ev_against, may_fall=fallmore,
                near_low_note="Price 52-week low ke paas hai. Ye apne aap mein kharidne ka mauka NAHI hai." if price < lo52 * 1.05 else None)


def reg_news_count(db, symbol, days=120):
    from datetime import datetime, timedelta
    return len(db.scalars(select(News.id).where(News.symbol == symbol, News.category.in_(["regulatory", "litigation", "governance"]), News.sentiment == "negative",
                                                News.published_at > datetime.now() - timedelta(days=days))).all())


def dividend_history(db, symbol, face=None):
    return [dict(ex_date=str(a.ex_date), amount=a.amount, purpose=a.purpose) for a in
            reversed(store.dividends(db, CorpAction.symbol == symbol))]


def peers(db, ins: Instrument, limit=8):
    if not ins or not ins.industry:
        return []
    q = select(Instrument).where(Instrument.industry == ins.industry, Instrument.mcap.is_not(None))
    al = sorted(db.scalars(q), key=lambda i: abs(np.log(i.mcap / (ins.mcap or i.mcap))))
    return al[:limit + 1]
