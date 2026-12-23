"""Portfolio backtester: decide at the close, trade at the next open, pay all charges and slippage. Long-only, no leverage."""
import numpy as np
import pandas as pd

from . import strategies as S
from .charges import DEFAULT

RISK = dict(capital=500000, max_positions=10, risk_pct=1.0, stop_pct=None, trail_pct=None, slippage_pct=0.1, max_volume_pct=1.0)
_R = {k: float(v) for k, v in DEFAULT.items()}


def cost(side, val):
    """Float mirror of charges.compute for delivery trades (tested to agree), fast enough for the inner loop."""
    x, s = val * _R["exchange_nse_pct"] / 100, val * _R["sebi_pct"] / 100
    t = val * _R["stt_delivery_pct"] / 100 + x + s + (x + s) * _R["gst_pct"] / 100
    return t + (_R["dp_sell_flat"] if side == "SELL" else val * _R["stamp_delivery_buy_pct"] / 100)


def prepare(panel, symbols=None, size=50, start=None, end=None, warm=260):
    """Slice the market panel. The mask says which stock was tradable by the strategy on which date."""
    ix = panel["close"].index
    lo = 0 if start is None else max(0, ix.searchsorted(pd.Timestamp(start)) - warm)
    hi = len(ix) if end is None else ix.searchsorted(pd.Timestamp(end), side="right")
    if symbols:
        cols = [s for s in symbols if s in panel["close"].columns]
        if not cols:
            raise ValueError("In symbols ka price data nahi mila")
        mask = pd.DataFrame(True, ix, cols)
    else:
        m = S.universe_mask(panel["turnover"], size)
        m = m.iloc[lo:hi]
        cols = list(m.columns[m.any()])
        mask = m[cols]
    P = {k: panel[k][cols].iloc[lo:hi].astype(float) for k in ("open", "high", "low", "close", "volume", "turnover")}
    return P, mask.reindex(P["close"].index)[cols]


def compute_signals(P, mask, key, params, div_events=None):
    cl = P["close"]
    if key == "buy_hold":
        return None
    if key in ("momentum", "dividend"):
        return S.rebalance_targets(key, cl, mask, params, div_events)
    n, m = cl.shape
    E, X, R = np.zeros((n, m), bool), np.zeros((n, m), bool), np.full((n, m), -9.0)
    for j, s in enumerate(cl.columns):
        df = pd.DataFrame({k: P[k][s] for k in P}).dropna(subset=["close"])
        if len(df) < 60:
            continue
        e, x, r = S.signals(key, df, params)
        at = cl.index.get_indexer(df.index)
        E[at, j], X[at, j], R[at, j] = e.values, x.values, r.values
    return E & mask.values, X, R


def run(P, mask, key, params, risk=None, start=None, div_events=None, sig=None, cost_mult=1.0):
    rk = RISK | {k: v for k, v in (risk or {}).items() if v is not None}
    stop = rk["stop_pct"] if rk["stop_pct"] is not None else S.TEMPLATES[key]["stop"]
    trail = rk["trail_pct"] if rk["trail_pct"] is not None else 0
    slip = rk["slippage_pct"] / 100 * cost_mult
    sig = compute_signals(P, mask, key, params, div_events) if sig is None else sig
    ix, cols = P["close"].index, list(P["close"].columns)
    O, H, L, C, V = (P[k].values for k in ("open", "high", "low", "close", "volume"))
    i0 = ix.searchsorted(pd.Timestamp(start)) if start else 0
    if i0 >= len(ix) - 2:
        raise ValueError("Is period mein data kam hai")
    cash, pos, trades, eq, rej = float(rk["capital"]), {}, [], [], 0
    lastc = np.full(len(cols), np.nan)
    volavg = P["volume"].rolling(20, min_periods=5).mean().values
    costs = 0.0
    maxpos = int(params.get("top", rk["max_positions"])) if key in ("momentum", "dividend") else int(rk["max_positions"])
    buys, sells = [], {}

    def close_pos(j, i, px, why):
        nonlocal cash, costs
        p = pos.pop(j)
        px *= 1 - slip
        val = px * p["qty"]
        c = cost("SELL", val) * cost_mult
        cash += val - c
        costs += c
        net = val - c - p["paid"]
        trades.append(dict(symbol=cols[j], entry=str(p["date"].date()), exit=str(ix[i].date()), qty=p["qty"], buy=round(p["px"], 2), sell=round(px, 2),
                           net=round(net, 2), ret=round(net / p["paid"] * 100, 2), days=i - p["i"], why=why, costs=round(c + p["c"], 2)))

    for i in range(max(i0, 1), len(ix)):
        # 1. orders decided at yesterday's close execute at today's open
        for j, why in list(sells.items()):
            if j in pos and not np.isnan(O[i, j]):
                close_pos(j, i, O[i, j], why)
                sells.pop(j)
            elif j not in pos:
                sells.pop(j)
        equity = cash + sum(p["qty"] * (O[i, j] if not np.isnan(O[i, j]) else lastc[j]) for j, p in pos.items())
        for j in buys:
            if j in pos or len(pos) >= maxpos or np.isnan(O[i, j]):
                continue
            px = O[i, j] * (1 + slip)
            slot = equity / maxpos
            q = slot / px
            if stop and key not in ("buy_hold", "momentum", "dividend"):
                q = min(q, equity * rk["risk_pct"] / 100 / (px * stop / 100))
            cap = volavg[i - 1, j] * rk["max_volume_pct"] / 100
            if q > cap:
                rej += 1
                q = cap
            q = int(min(q, cash / (px * 1.0025)))
            if q < 1:
                rej += 1
                continue
            c = cost("BUY", px * q) * cost_mult
            cash -= px * q + c
            costs += c
            pos[j] = dict(qty=q, px=px, paid=px * q + c, c=c, date=ix[i], i=i, hi=px, stop=px * (1 - stop / 100) if stop else 0)
        buys = []
        # 2. protective stops inside the day; a gap through the stop fills at the open, not at the stop
        for j in list(pos):
            p = pos[j]
            if np.isnan(L[i, j]):
                continue
            if p["stop"] and L[i, j] <= p["stop"]:
                close_pos(j, i, min(O[i, j], p["stop"]) if p["i"] != i else p["stop"], "Gap ke saath stop-loss" if O[i, j] < p["stop"] and p["i"] != i else "Stop-loss")
                continue
            if trail:
                p["hi"] = max(p["hi"], H[i, j])
                p["stop"] = max(p["stop"], p["hi"] * (1 - trail / 100))
        ok = ~np.isnan(C[i])
        lastc[ok] = C[i][ok]
        eq.append(cash + sum(p["qty"] * lastc[j] for j, p in pos.items()))
        # 3. decide for tomorrow with today's close
        if key == "buy_hold":
            if i == max(i0, 1):
                pick = [j for j in range(len(cols)) if mask.values[i, j] and ok[j]]
                maxpos = min(len(pick), 50) if pick else 1
                buys = sorted(pick, key=lambda j: -np.nan_to_num(P["turnover"].values[i, j]))[:maxpos]
        elif key in ("momentum", "dividend"):
            if ix[i] in sig:
                want = {cols.index(s) for s in sig[ix[i]]}
                sells = {j: "Rebalance" for j in pos if j not in want}
                buys = [j for j in want if j not in pos]
        else:
            E, X, R = sig
            for j in pos:
                if X[i, j]:
                    sells[j] = "Exit signal"
            free = maxpos - len(pos) + len(sells)
            buys = sorted((j for j in np.flatnonzero(E[i]) if j not in pos), key=lambda j: -R[i, j])[:max(free, 0)]
    s = pd.Series(eq, ix[max(i0, 1):])
    openp = [dict(symbol=cols[j], entry=str(p["date"].date()), qty=p["qty"], buy=round(p["px"], 2), last=round(float(lastc[j]), 2),
                  ret=round((lastc[j] * p["qty"] / p["paid"] - 1) * 100, 2)) for j, p in pos.items()]
    return dict(equity=s, trades=trades, open=openp, costs=costs, rejected=rej, capital=float(rk["capital"]))


def stats(eq: pd.Series, trades, capital, costs=0.0, bench: pd.Series | None = None, rf=6.5) -> dict:
    r = eq.pct_change().dropna()
    yrs = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    tot = eq.iloc[-1] / capital - 1
    dd = eq / np.maximum(eq.cummax(), capital) - 1
    longest = cur = 0
    for v in dd.values:
        cur = cur + 1 if v < -1e-9 else 0
        longest = max(longest, cur)
    w, l = [t["net"] for t in trades if t["net"] > 0], [t["net"] for t in trades if t["net"] <= 0]
    streak = best = 0
    for t in sorted(trades, key=lambda t: t["exit"]):
        streak = streak + 1 if t["net"] <= 0 else 0
        best = max(best, streak)
    ex = r - rf / 100 / 252
    down = np.sqrt((np.minimum(ex, 0) ** 2).mean()) if len(r) else 0
    x = lambda v, n=2: round(float(v), n) if v is not None and np.isfinite(v) else None  # noqa: E731
    out = dict(total_return=x(tot * 100), cagr=x(((1 + tot) ** (1 / yrs) - 1) * 100) if yrs >= 1 and tot > -1 else None, years=x(yrs, 1),
               volatility=x(r.std() * np.sqrt(252) * 100), sharpe=x(ex.mean() / r.std() * np.sqrt(252)) if len(r) > 60 and r.std() > 0 else None,
               sortino=x(ex.mean() / down * np.sqrt(252)) if len(r) > 60 and down > 0 else None, max_drawdown=x(dd.min() * 100), recovery_days=longest,
               recovering=bool(dd.iloc[-1] < -1e-9), trades=len(trades), win_rate=x(len(w) / len(trades) * 100, 1) if trades else None,
               loss_rate=x(len(l) / len(trades) * 100, 1) if trades else None, avg_win=x(np.mean(w)) if w else None, avg_loss=x(np.mean(l)) if l else None,
               profit_factor=x(sum(w) / -sum(l)) if l and sum(l) < 0 and w else None, expectancy=x(np.mean([t["net"] for t in trades])) if trades else None,
               expectancy_pct=x(np.mean([t["ret"] for t in trades])) if trades else None, max_consec_losses=best, costs=x(costs), final=x(eq.iloc[-1]))
    if bench is not None and len(bench):
        b = bench.reindex(eq.index).ffill().bfill()
        out["benchmark_return"] = x((b.iloc[-1] / b.iloc[0] - 1) * 100)
        out["benchmark_dd"] = x((b / b.cummax() - 1).min() * 100)
        out["excess_return"] = x(tot * 100 - out["benchmark_return"])
    return out


def regimes(eq, bench) -> list[dict]:
    """Split daily returns by what the market looked like the day before (NIFTY vs its 200 DMA, and its volatility)."""
    b = bench
    up = (b > b.rolling(200, min_periods=100).mean()).shift().reindex(eq.index)
    v = b.pct_change().rolling(20).std()
    hv = (v > v.rolling(250, min_periods=60).median()).shift().reindex(eq.index)
    r, br, out = eq.pct_change(), b.pct_change().reindex(eq.index), []
    for n, m in (("Bull market (NIFTY > 200 DMA)", up == True), ("Bear market (NIFTY < 200 DMA)", up == False),  # noqa: E712
                 ("High volatility", hv == True), ("Low volatility", hv == False)):  # noqa: E712
        x = r[m].dropna()
        if len(x) > 20:
            out.append(dict(name=n, days=len(x), strategy=round(float(((1 + x).prod() - 1) * 100), 1), nifty=round(float(((1 + br[m].fillna(0)).prod() - 1) * 100), 1)))
    return out


def monte_carlo(trades, capital, n=1000, seed=7) -> dict | None:
    """Shuffle the order of trades: how bad could the drawdown have been with the same trades?"""
    if len(trades) < 20:
        return None
    x = np.array([t["net"] for t in trades]) / capital
    rng = np.random.default_rng(seed)
    dds = []
    for _ in range(n):
        e = 1 + np.cumsum(rng.permutation(x))
        dds.append((e / np.maximum(np.maximum.accumulate(e), 1) - 1).min() * 100)
    return dict(median_dd=round(float(np.median(dds)), 1), worst5_dd=round(float(np.percentile(dds, 5)), 1), runs=n)


def grid(key, params, n=3):
    """Small grid around the allowed ranges for the first two numeric parameters."""
    ps = list(S.TEMPLATES[key]["params"].items())[:2]
    if not ps:
        return []
    ax = []
    for k, (dv, lo, hi, _) in ps:
        vals = sorted({max(lo, dv * .6), dv, min(hi, dv * 1.5)})
        ax.append((k, [round(v) if isinstance(dv, int) else round(v, 2) for v in vals]))
    combos = [{ax[0][0]: a} for a in ax[0][1]] if len(ax) == 1 else [{ax[0][0]: a, ax[1][0]: b} for a in ax[0][1] for b in ax[1][1]]
    return [params | c for c in combos if not (key in ("ma_cross", "macd") and (params | c)["fast"] >= (params | c)["slow"])]


def score(st):
    return (st["sharpe"] if st["sharpe"] is not None else -9) if st["trades"] >= 5 else -9


def full(panel, bench, key, params, risk=None, symbols=None, size=50, start=None, end=None, div_events=None, deep=True, progress=None) -> dict:
    """In-sample/out-of-sample split, walk-forward, sensitivity, cost stress, regimes, Monte Carlo."""
    say = progress or (lambda *_: None)
    params = S.clean_params(key, params)
    P, mask = prepare(panel, symbols, size, start, end)
    ix = P["close"].index
    s0 = pd.Timestamp(start) if start else ix[min(260, len(ix) // 4)]
    say("Main backtest")
    base = run(P, mask, key, params, risk, s0, div_events)
    eq, cap = base["equity"], base["capital"]
    b = bench.reindex(eq.index).ffill()
    st = stats(eq, base["trades"], cap, base["costs"], b)
    out = dict(stats=st, equity=[dict(d=str(d.date()), v=round(float(v), 2), b=round(float(q / b.iloc[0] * cap), 2)) for d, v, q in zip(eq.index, eq, b)],
               trades=base["trades"][-400:], open=base["open"], rejected=base["rejected"], regimes=regimes(eq, bench), monte_carlo=monte_carlo(base["trades"], cap),
               period=[str(eq.index[0].date()), str(eq.index[-1].date())], params=params, key=key, name=S.TEMPLATES[key]["name"], symbols=symbols, universe_size=None if symbols else size,
               monthly=[dict(m=str(k), r=round(float(v) * 100, 2)) for k, v in eq.resample("ME").last().pct_change().dropna().rename(lambda d: d.strftime("%Y-%m")).items()])
    cut = eq.index[int(len(eq) * .7)]

    def seg(a, z=None, prm=params, sg=None, cm=1.0):
        PP = P if z is None else {k: v.loc[:z] for k, v in P.items()}
        r = run(PP, mask if z is None else mask.loc[:z], key, prm, risk, a, div_events, sg, cm)
        return stats(r["equity"], r["trades"], cap, r["costs"], bench)
    say("Out-of-sample")
    out["oos"] = dict(split=str(cut.date()), in_sample=seg(s0, cut), out_sample=seg(cut))
    say("Cost stress")
    out["stress"] = [dict(name=f"Charges + slippage x{m}", **{k: v for k, v in seg(s0, cm=m).items() if k in ("total_return", "cagr", "max_drawdown", "sharpe")}) for m in (2, 3)]
    if deep and (g := grid(key, params)):
        say("Sensitivity")
        sens, sigs = [], []
        for prm in g:
            sg = compute_signals(P, mask, key, prm, div_events)
            sigs.append((prm, sg))
            x = seg(s0, None, prm, sg)
            sens.append(dict(params={k: prm[k] for k in list(S.TEMPLATES[key]["params"])[:2]}, total_return=x["total_return"], sharpe=x["sharpe"], max_drawdown=x["max_drawdown"], trades=x["trades"]))
        out["sensitivity"] = sens
        say("Walk-forward")
        d, folds, k = eq.index, [], 4
        n = len(d)
        for f in range(1, k):
            tr0, te0, te1 = d[0], d[n * f // k], d[min(n * (f + 1) // k, n) - 1]
            best = max(sigs, key=lambda ps: score(seg(tr0, te0, ps[0], _cut(ps[1], len(P["close"].loc[:te0])))))
            tst = seg(te0, te1, best[0], _cut(best[1], len(P["close"].loc[:te1])))
            folds.append(dict(train=[str(tr0.date()), str(te0.date())], test=[str(te0.date()), str(te1.date())],
                              chosen={q: best[0][q] for q in list(S.TEMPLATES[key]["params"])[:2]}, test_return=tst["total_return"], benchmark=tst.get("benchmark_return"),
                              sharpe=tst["sharpe"], max_drawdown=tst["max_drawdown"], trades=tst["trades"]))
        out["walk_forward"] = folds
    out["verdict"] = verdict(out)
    return out


def _cut(sig, n):
    return tuple(a[:n] for a in sig) if isinstance(sig, tuple) else sig


def verdict(o) -> dict:
    st, oo = o["stats"], o["oos"]["out_sample"]
    good, bad = [], []
    (good if (st.get("excess_return") or 0) > 0 else bad).append(f"NIFTY ke mukable {st.get('excess_return') or 0:+.1f}% (charges ke baad)")
    (good if (oo["total_return"] or 0) > (oo.get("benchmark_return") or 0) else bad).append(f"Out-of-sample return {oo['total_return']}% vs NIFTY {oo.get('benchmark_return')}%")
    if st["trades"] < 30 and o["key"] != "buy_hold":
        bad.append(f"Sirf {st['trades']} trades: statistically bharosa karne layak sample nahi")
    if o.get("sensitivity"):
        pos = sum((s["total_return"] or 0) > 0 for s in o["sensitivity"])
        (good if pos >= .7 * len(o["sensitivity"]) else bad).append(f"{pos}/{len(o['sensitivity'])} parameter settings mein positive")
    if o.get("walk_forward"):
        w = sum((f["test_return"] or 0) > (f["benchmark"] or 0) for f in o["walk_forward"])
        (good if w * 2 > len(o["walk_forward"]) else bad).append(f"Walk-forward: {w}/{len(o['walk_forward'])} test periods mein NIFTY se behtar")
    if (st["max_drawdown"] or 0) < -30:
        bad.append(f"Beech mein {-st['max_drawdown']:.0f}% tak ki girawat aayi: itna sehna mushkil hota hai")
    if (o["stress"][0]["total_return"] or 0) < 0 < (st["total_return"] or 0):
        bad.append("Charges double hote hi strategy loss mein chali jati hai")
    lab = "Robust dikhti hai" if len(bad) == 0 else "Mixed evidence" if len(good) >= len(bad) else "Kamzor evidence"
    return dict(label=lab, good=good, bad=bad, note="Past performance future profit ki guarantee nahi hai.")
