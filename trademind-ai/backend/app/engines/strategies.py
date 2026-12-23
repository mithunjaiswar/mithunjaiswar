"""Strategy templates. A template returns target signals computed from data up to and including each close.

Signals are acted on at the NEXT session's open by both the backtester and the paper engine, so nothing here can
trade on a price it has not seen.
"""
import numpy as np
import pandas as pd

from . import indicators as I

T = lambda name, style, desc, params, stop=8, trail=0: dict(name=name, style=style, desc=desc, params=params, stop=stop, trail=trail)  # noqa: E731
# params: key -> (default, min, max, label)
TEMPLATES = {
    "buy_hold": T("Buy & hold (equal weight)", "Long-term investing", "Pehle din barabar paisa lagao aur hold karo. Benchmark ke liye best.", {}, 0),
    "ma_cross": T("Moving average crossover", "Positional trading", "Fast EMA slow EMA ke upar jaye to entry, neeche aaye to exit.",
                  {"fast": (20, 5, 50, "Fast EMA"), "slow": (50, 20, 200, "Slow EMA")}, 10),
    "trend": T("Trend following (200 EMA + Supertrend)", "Trend following", "Price 200 EMA ke upar ho aur Supertrend green ho tabhi andar.",
               {"st_len": (10, 7, 20, "Supertrend length"), "st_mult": (3, 2, 5, "Supertrend multiplier")}, 12),
    "breakout": T("Donchian breakout", "Breakout trading", "N-session high ke upar volume ke saath close par entry, M-session low par exit.",
                  {"entry": (55, 20, 120, "Entry high sessions"), "exit": (20, 5, 60, "Exit low sessions"), "vol": (1.3, 1, 3, "Volume multiple")}, 8),
    "rsi": T("RSI pullback in uptrend", "Swing trading", "Uptrend (200 EMA ke upar) mein RSI oversold ho to entry, RSI recover hone par exit.",
             {"low": (35, 15, 45, "RSI entry below"), "high": (60, 50, 80, "RSI exit above"), "len": (14, 2, 21, "RSI length")}, 7),
    "mean_rev": T("Bollinger mean reversion", "Mean reversion", "Lower band ke neeche close par entry, middle band par exit; sirf uptrend stocks.",
                  {"len": (20, 10, 40, "Band length"), "k": (2, 1.5, 3, "Std deviations")}, 7),
    "vwap": T("Rolling VWAP reclaim", "VWAP strategies", "Price 20-session VWAP wapas paaye volume ke saath to entry; neeche close par exit. (Daily data; intraday VWAP ke liye broker feed chahiye.)",
              {"len": (20, 10, 60, "VWAP sessions"), "vol": (1.2, 1, 3, "Volume multiple")}, 7),
    "macd": T("MACD momentum", "Swing trading", "MACD signal ke upar cross + price 50 EMA ke upar.", {"fast": (12, 5, 20, "Fast"), "slow": (26, 15, 50, "Slow"), "sig": (9, 5, 15, "Signal")}, 8),
    "momentum": T("Cross-sectional momentum", "Momentum trading", "Har mahine universe ke sabse mazboot stocks (pichle N sessions return, aakhri 20 chhod kar).",
                  {"look": (180, 60, 250, "Lookback sessions"), "top": (10, 3, 30, "Stocks held")}, 0),
    "dividend": T("Dividend yield", "Dividend investing", "Har quarter pichle 12 mahine ke NSE-announced dividends ke hisaab se sabse zyada yield (12% cap) wale stocks.",
                  {"top": (10, 3, 30, "Stocks held")}, 0),
    "custom": T("Custom rules", "Strategy builder", "Apne indicator rules se entry aur exit banao.", {}, 8),
}
UNAVAILABLE = {
    "Intraday trading": "Intraday backtest ke liye minute-level licensed data chahiye (jaise Kite Connect paid plan). Daily data se iska imitation galat hota.",
    "Fundamental investing": "Point-in-time fundamentals (us din jo pata tha) free mein available nahi. Aaj ke data se purana test karna future data leakage hota.",
}
IND = ["close", "open", "high", "low", "volume", "sma", "ema", "rsi", "atr_pct", "adx", "roc", "high_n", "low_n", "vol_avg", "vwap", "supertrend", "macd_hist"]
OPS = [">", "<", "crosses_above", "crosses_below"]


def operand(df, spec):
    """spec: {"ind": "ema", "n": 20} or {"value": 30}, optional "mult"."""
    if "value" in spec and spec.get("ind") in (None, "", "value"):
        return pd.Series(float(spec["value"]), df.index)
    k, n = spec["ind"], int(spec.get("n") or 14)
    if k not in IND or not 1 <= n <= 400:
        raise ValueError(f"Unknown indicator: {k}")
    s = {"sma": lambda: I.sma(df.close, n), "ema": lambda: I.ema(df.close, n), "rsi": lambda: I.rsi(df.close, n), "atr_pct": lambda: I.atr(df, n) / df.close * 100,
         "adx": lambda: I.adx(df, n)[0], "roc": lambda: (df.close / df.close.shift(n) - 1) * 100, "high_n": lambda: df.high.rolling(n).max().shift(1),
         "low_n": lambda: df.low.rolling(n).min().shift(1), "vol_avg": lambda: df.volume.rolling(n).mean().shift(1), "vwap": lambda: I.vwap(df, n),
         "supertrend": lambda: I.supertrend(df, n)[0], "macd_hist": lambda: I.macd(df.close)[2]}.get(k, lambda: df[k])()
    return s * float(spec.get("mult") or 1)


def rules(df, rs, any_=False):
    out = None
    for r in rs or []:
        a, b, op = operand(df, r["left"]), operand(df, r["right"]), r["op"]
        if op not in OPS:
            raise ValueError(f"Unknown operator: {op}")
        ok = a.notna() & b.notna()
        x = {">": lambda: a > b, "<": lambda: a < b, "crosses_above": lambda: (a > b) & (a.shift() <= b.shift()),
             "crosses_below": lambda: (a < b) & (a.shift() >= b.shift())}[op]() & ok
        out = x if out is None else (out | x if any_ else out & x)
    return out if out is not None else pd.Series(False, df.index)


def signals(key, df, p) -> tuple[pd.Series, pd.Series, pd.Series]:
    """(entry, exit, rank). rank orders candidates when there are more signals than free slots."""
    c = df.close
    rank = (c / c.shift(60) - 1).fillna(-9)
    if key == "ma_cross":
        a, b = I.ema(c, int(p["fast"])), I.ema(c, int(p["slow"]))
        return (a > b) & (a.shift() <= b.shift()), a < b, rank
    if key == "trend":
        e, (_, t) = I.ema(c, 200), I.supertrend(df, int(p["st_len"]), float(p["st_mult"]))
        on = (c > e) & (t > 0)
        return on & ~on.shift(fill_value=False), t < 0, rank
    if key == "breakout":
        hi, lo = df.high.rolling(int(p["entry"])).max().shift(), df.low.rolling(int(p["exit"])).min().shift()
        return (c > hi) & (df.volume > float(p["vol"]) * df.volume.rolling(20).mean().shift()), c < lo, rank
    if key == "rsi":
        r = I.rsi(c, int(p["len"]))
        return (r < float(p["low"])) & (c > I.ema(c, 200)), r > float(p["high"]), -r.fillna(100)
    if key == "mean_rev":
        _, m, lo = I.bollinger(c, int(p["len"]), float(p["k"]))
        return (c < lo) & (c > I.ema(c, 200)), c > m, -(c / m - 1).fillna(0)
    if key == "vwap":
        v = I.vwap(df, int(p["len"]))
        return (c > v) & (c.shift() <= v.shift()) & (df.volume > float(p["vol"]) * df.volume.rolling(20).mean().shift()) & (c > I.ema(c, 50)), c < v, rank
    if key == "macd":
        _, _, h = I.macd(c, int(p["fast"]), int(p["slow"]), int(p["sig"]))
        return (h > 0) & (h.shift() <= 0) & (c > I.ema(c, 50)), h < 0, rank
    if key == "custom":
        return rules(df, p.get("entry")), rules(df, p.get("exit"), True), rank
    raise ValueError(f"No per-stock signals for {key}")


def defaults(key):
    return {k: v[0] for k, v in TEMPLATES[key]["params"].items()}


def clean_params(key, params) -> dict:
    if key not in TEMPLATES:
        raise ValueError("Unknown strategy")
    if key == "custom":
        p = {"entry": (params or {}).get("entry") or [], "exit": (params or {}).get("exit") or []}
        if not p["entry"]:
            raise ValueError("Kam se kam ek entry rule chahiye")
        return p
    out = {}
    for k, (dv, lo, hi, lab) in TEMPLATES[key]["params"].items():
        v = float((params or {}).get(k, dv))
        if not lo <= v <= hi:
            raise ValueError(f"{lab} {lo} se {hi} ke beech hona chahiye")
        out[k] = v
    if key in ("ma_cross", "macd") and out["fast"] >= out["slow"]:
        raise ValueError("Fast period slow se chhota hona chahiye")
    return out


def rebalance_targets(key, close, turnover_ok, p, div_events=None):
    """date -> list of symbols to hold, decided at that date's close."""
    ix = close.index
    per = ix.to_period("M" if key == "momentum" else "Q")
    ends = [i for i in range(len(ix) - 1) if per[i] != per[i + 1]]
    from ..market.calendar import next_trading_day      # is the latest session itself a period end?
    if pd.Timestamp(next_trading_day(ix[-1].date())).to_period("M" if key == "momentum" else "Q") != per[-1]:
        ends.append(len(ix) - 1)
    out = {}
    if key == "momentum":
        n = int(p["look"])
        for i in ends:
            if i < n:
                continue
            m = close.iloc[i - 20] / close.iloc[i - n] - 1
            m = m[turnover_ok.iloc[i] & close.iloc[i].notna()].dropna()
            out[ix[i]] = list(m[m > 0].sort_values(ascending=False).index[:int(p["top"])])
    else:
        dv = pd.DataFrame(0.0, ix, close.columns)
        for sym, d, amt in div_events or []:
            j = ix.searchsorted(pd.Timestamp(d))
            if sym in dv.columns and j < len(ix):
                dv.iloc[j, dv.columns.get_loc(sym)] += amt
        t = dv.rolling(250, min_periods=200).sum()
        for i in ends:
            y = (t.iloc[i] / close.iloc[i])
            y = y[turnover_ok.iloc[i] & (y > .005) & (y < .12)].dropna()
            if len(y):
                out[ix[i]] = list(y.sort_values(ascending=False).index[:int(p["top"])])
    return out


def universe_mask(turnover: pd.DataFrame, size: int) -> pd.DataFrame:
    """Point-in-time universe: the `size` most-traded stocks by trailing 60-session median turnover, as known then.

    It includes companies that were later delisted, which removes survivorship bias.
    """
    med = turnover.rolling(60, min_periods=40).median()
    # refresh monthly so membership does not flicker
    per = pd.Series(turnover.index.to_period("M"), turnover.index)
    first = per != per.shift()
    r = med.where(first, np.nan).ffill()
    r = r.where(med.notna())
    return r.rank(axis=1, ascending=False) <= size
