"""Technical indicators. Each uses only current and past bars, and is NaN until it has enough history."""
import numpy as np
import pandas as pd


def sma(s, n):
    return s.rolling(n).mean()


def _smooth(s, n, k):
    """Exponential smoothing seeded with the mean of the first n valid values. A plain loop: pandas overhead is 20x here."""
    x = np.asarray(s, float)
    ok = np.flatnonzero(~np.isnan(x))
    out = np.full(len(x), np.nan)
    if len(ok) >= n:
        v = x[ok]
        cur = float(v[:n].mean())
        res, j = [cur], 1 - k
        for y in v[n:].tolist():
            cur = cur * j + y * k
            res.append(cur)
        out[ok[n - 1:]] = res
    return pd.Series(out, s.index)


def ema(s, n):
    """EMA seeded with the SMA of the first n values (the textbook/TA-Lib convention)."""
    return _smooth(s, n, 2 / (n + 1))


def wilder(s, n):
    """Wilder smoothing seeded with the simple mean of the first n values."""
    return _smooth(s, n, 1 / n)


def rsi(close, n=14):
    d = close.diff()
    up, dn = wilder(d.clip(lower=0), n), wilder(-d.clip(upper=0), n)
    out = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    return out.where(dn != 0, np.where(up > 0, 100.0, 50.0)).where(up.notna())


def macd(close, fast=12, slow=26, signal=9):
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    return line, sig, line - sig


def true_range(df):
    h, lo, c = df.high.values, df.low.values, df.close.values
    pc = np.r_[np.nan, c[:-1]] if len(c) else c
    return pd.Series(np.maximum(h - lo, np.maximum(np.abs(h - pc), np.abs(lo - pc))), df.index)


def atr(df, n=14):
    return wilder(true_range(df), n)


def adx(df, n=14):
    up, dn = df.high.diff(), -df.low.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index).where(up.notna())
    ndm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index).where(up.notna())
    a = atr(df, n).replace(0, np.nan)
    pdi, ndi = 100 * wilder(pdm, n) / a, 100 * wilder(ndm, n) / a
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
    return wilder(dx, n), pdi, ndi


def bollinger(close, n=20, k=2.0):
    m, sd = sma(close, n), close.rolling(n).std(ddof=0)
    return m + k * sd, m, m - k * sd


def vwap(df, n=20):
    """Rolling n-session VWAP from daily bars (intraday session VWAP needs intraday data)."""
    tp = (df.high + df.low + df.close) / 3
    return (tp * df.volume).rolling(n).sum() / df.volume.rolling(n).sum().replace(0, np.nan)


def session_vwap(df):
    tp = (df.high + df.low + df.close) / 3
    day = df.index.date
    return (tp * df.volume).groupby(day).cumsum() / df.volume.groupby(day).cumsum().replace(0, np.nan)


def supertrend(df, n=10, mult=3.0):
    a, mid = atr(df, n).values, ((df.high + df.low) / 2).values
    up, lo, c = (mid + mult * a).tolist(), (mid - mult * a).tolist(), df.close.tolist()
    line, trend = [np.nan] * len(c), [0.0] * len(c)
    start = int(np.argmax(~np.isnan(a))) if (~np.isnan(a)).any() else len(c)
    for i in range(start, len(c)):
        if i == start:
            t = 1.0 if c[i] >= mid[i] else -1.0
        else:
            if not (up[i] < up[i - 1] or c[i - 1] > up[i - 1]):
                up[i] = up[i - 1]
            if not (lo[i] > lo[i - 1] or c[i - 1] < lo[i - 1]):
                lo[i] = lo[i - 1]
            if t == 1 and c[i] < lo[i]:
                t = -1.0
            elif t == -1 and c[i] > up[i]:
                t = 1.0
        trend[i] = t
        line[i] = lo[i] if t == 1 else up[i]
    return pd.Series(line, df.index), pd.Series(trend, df.index)


def stoch_rsi(close, n=14, k=3, d=3):
    r = rsi(close, n)
    lo, hi = r.rolling(n).min(), r.rolling(n).max()
    raw = 100 * (r - lo) / (hi - lo).replace(0, np.nan)
    kk = raw.rolling(k).mean()
    return kk, kk.rolling(d).mean()


def obv(df):
    return (np.sign(df.close.diff()).fillna(0) * df.volume).cumsum()


def ichimoku(df):
    def mid(n):
        return (df.high.rolling(n).max() + df.low.rolling(n).min()) / 2
    ten, kij = mid(9), mid(26)
    # The cloud visible at bar t was computed 26 bars earlier: no future data.
    return dict(tenkan=ten, kijun=kij, span_a=((ten + kij) / 2).shift(26), span_b=mid(52).shift(26))


def fibonacci(df, n=120):
    w = df.tail(n)
    hi, lo = float(w.high.max()), float(w.low.min())
    rising = w.high.idxmax() >= w.low.idxmin()
    levels = {}
    for r in (0, .236, .382, .5, .618, .786, 1):
        levels[f"{r * 100:g}%"] = round(hi - (hi - lo) * r if rising else lo + (hi - lo) * r, 2)
    return dict(high=hi, low=lo, direction="up" if rising else "down", levels=levels)


def heikin_ashi(df):
    c = (df.open + df.high + df.low + df.close) / 4
    o = np.empty(len(df))
    for i in range(len(df)):
        o[i] = (df.open.iloc[0] + df.close.iloc[0]) / 2 if i == 0 else (o[i - 1] + c.iloc[i - 1]) / 2
    o = pd.Series(o, df.index)
    return pd.DataFrame(dict(open=o, high=pd.concat([df.high, o, c], axis=1).max(axis=1),
                             low=pd.concat([df.low, o, c], axis=1).min(axis=1), close=c, volume=df.volume))


def pivots(df, w=5):
    """Confirmed swing points: (position, price). A pivot is only known w bars after it happens."""
    h, lo = df.high.values, df.low.values
    if len(h) < 2 * w + 1:
        return [], []
    win = np.lib.stride_tricks.sliding_window_view
    a = np.flatnonzero((h[w:-w] == win(h, 2 * w + 1).max(1)) & (h[w:-w] > h[w - 1:-w - 1])) + w
    b = np.flatnonzero((lo[w:-w] == win(lo, 2 * w + 1).min(1)) & (lo[w:-w] < lo[w - 1:-w - 1])) + w
    return [(int(i), float(h[i])) for i in a], [(int(i), float(lo[i])) for i in b]


def support_resistance(df, n=250, w=5):
    """Cluster swing points that lie within half an ATR; a zone needs at least two touches."""
    d = df.tail(n)
    a = atr(df).iloc[-1]
    if len(d) < 60 or not a or np.isnan(a):
        return []
    hi, lo = pivots(d, w)
    pts = sorted([(p, i) for i, p in hi + lo])
    zones, cur = [], []
    for p, i in pts:
        if cur and p - np.mean([x[0] for x in cur]) > a * 0.75:
            zones.append(cur)
            cur = []
        cur.append((p, i))
    if cur:
        zones.append(cur)
    c = float(d.close.iloc[-1])
    out = []
    for z in zones:
        if len(z) >= 2:
            ps = [x[0] for x in z]
            m = float(np.mean(ps))
            out.append(dict(kind="support" if m < c else "resistance", price=round(m, 2), low=round(min(ps), 2),
                            high=round(max(ps), 2), touches=len(z), distance_pct=round((m / c - 1) * 100, 2),
                            last=str(d.index[max(x[1] for x in z)].date())))
    return sorted(out, key=lambda z: z["price"])


def divergence(df, n=60, w=4):
    """Regular divergence between the last two confirmed swing points of price and RSI."""
    d = df.tail(n)
    r = rsi(df.close).tail(n).values
    hi, lo = pivots(d, w)
    if len(lo) >= 2:
        (i, a), (j, b) = lo[-2:]
        if b < a and r[j] > r[i] + 2 and len(d) - j < 15:
            return dict(kind="bullish", text=f"Price ne lower low banaya, RSI ne higher low ({r[i]:.0f} → {r[j]:.0f})")
    if len(hi) >= 2:
        (i, a), (j, b) = hi[-2:]
        if b > a and r[j] < r[i] - 2 and len(d) - j < 15:
            return dict(kind="bearish", text=f"Price ne higher high banaya, RSI ne lower high ({r[i]:.0f} → {r[j]:.0f})")
    return None


def resample(df, tf):
    rule = {"1w": "W-FRI", "1M": "ME", "1h": "1h", "4h": "4h"}.get(tf, tf)
    kw = {"origin": "start_day", "offset": "15min"} if tf in ("1h", "4h", "3min") else {}
    agg = dict(open="first", high="max", low="min", close="last", volume="sum")
    g = df.resample(rule, **kw)
    out = g.agg(agg)
    if tf in ("1w", "1M"):            # label with the last real session, never with a future week/month end
        out.index = pd.DatetimeIndex(df.index.to_series().resample(rule).max())
    return out.dropna(subset=["close"])


def drawdown(s):
    return s / s.cummax() - 1
