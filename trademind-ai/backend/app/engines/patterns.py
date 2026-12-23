"""Candlestick pattern detection (vectorised) with trend context, and measured historical outcomes."""
import numpy as np
import pandas as pd

# key: (name, bias, bars, required prior trend)
META = {
    "doji": ("Doji", "neutral", 1, None), "dragonfly_doji": ("Dragonfly Doji", "bullish", 1, "down"),
    "gravestone_doji": ("Gravestone Doji", "bearish", 1, "up"), "hammer": ("Hammer", "bullish", 1, "down"),
    "inverted_hammer": ("Inverted Hammer", "bullish", 1, "down"), "hanging_man": ("Hanging Man", "bearish", 1, "up"),
    "shooting_star": ("Shooting Star", "bearish", 1, "up"),
    "bullish_engulfing": ("Bullish Engulfing", "bullish", 2, "down"),
    "bearish_engulfing": ("Bearish Engulfing", "bearish", 2, "up"),
    "morning_star": ("Morning Star", "bullish", 3, "down"), "evening_star": ("Evening Star", "bearish", 3, "up"),
    "bullish_harami": ("Bullish Harami", "bullish", 2, "down"), "bearish_harami": ("Bearish Harami", "bearish", 2, "up"),
    "piercing": ("Piercing Pattern", "bullish", 2, "down"), "dark_cloud": ("Dark Cloud Cover", "bearish", 2, "up"),
    "bullish_marubozu": ("Bullish Marubozu", "bullish", 1, None), "bearish_marubozu": ("Bearish Marubozu", "bearish", 1, None),
    "spinning_top": ("Spinning Top", "neutral", 1, None),
    "three_white_soldiers": ("Three White Soldiers", "bullish", 3, None),
    "three_black_crows": ("Three Black Crows", "bearish", 3, None),
    "tweezer_top": ("Tweezer Top", "bearish", 2, "up"), "tweezer_bottom": ("Tweezer Bottom", "bullish", 2, "down"),
}


def _sh(a, n):
    out = np.full(a.shape, np.nan)
    out[n:] = a[:-n]
    return out


def detect(o, h, l, c) -> dict[str, np.ndarray]:
    """Works on 1-D (one stock) or 2-D (date x stock) arrays. Uses only the pattern bars and earlier ones."""
    with np.errstate(all="ignore"):
        o, h, l, c = (np.asarray(x, dtype=float) for x in (o, h, l, c))
        rng, body = h - l, np.abs(c - o)
        up, lo = h - np.maximum(o, c), np.minimum(o, c) - l
        r = np.where(rng > 0, rng, np.nan)
        bull, bear = c > o, c < o
        n = len(c)
        avg_body, avg_rng = np.full(c.shape, np.nan), np.full(c.shape, np.nan)
        if n > 10:
            ab, ar = pd.DataFrame(body), pd.DataFrame(rng)
            avg_body = ab.rolling(10).mean().shift(1).values.reshape(c.shape)
            avg_rng = ar.rolling(10).mean().shift(1).values.reshape(c.shape)
        # Trend before the pattern: 10-bar move ending at the bar before the pattern starts.
        def trend(k):
            m = _sh(c, k) / _sh(c, k + 10) - 1 if n > k + 10 else np.full(c.shape, np.nan)
            return m < -0.03, m > 0.03
        dn1, up1 = trend(1)
        dn2, up2 = trend(2)
        dn3, up3 = trend(3)
        long_ = body > avg_body * 1.1
        real = rng > avg_rng * 0.6            # ignore tiny, illiquid bars
        o1, h1, l1, c1, b1 = (_sh(x, 1) if n > 1 else np.full(c.shape, np.nan) for x in (o, h, l, c, body))
        o2, c2, b2 = (_sh(x, 2) if n > 2 else np.full(c.shape, np.nan) for x in (o, c, body))
        long1 = b1 > _nsh(avg_body, 1) * 1.1
        long2 = b2 > _nsh(avg_body, 2) * 1.1
        doji = (body <= 0.08 * r) & real
        small = body <= 0.35 * r
        P = {}
        P["dragonfly_doji"] = doji & (lo >= 0.65 * r) & (up <= 0.1 * r) & dn1
        P["gravestone_doji"] = doji & (up >= 0.65 * r) & (lo <= 0.1 * r) & up1
        P["doji"] = doji & (up >= 0.2 * r) & (lo >= 0.2 * r)
        ham = small & ~doji & (lo >= 2 * body) & (up <= 0.15 * r) & real
        inv = small & ~doji & (up >= 2 * body) & (lo <= 0.15 * r) & real
        P["hammer"], P["hanging_man"] = ham & dn1, ham & up1
        P["inverted_hammer"], P["shooting_star"] = inv & dn1, inv & up1
        P["bullish_engulfing"] = bull & (c1 < o1) & (o <= c1) & (c >= o1) & (body > b1) & long_ & dn2
        P["bearish_engulfing"] = bear & (c1 > o1) & (o >= c1) & (c <= o1) & (body > b1) & long_ & up2
        star = b1 < 0.4 * b2
        P["morning_star"] = (c2 < o2) & long2 & star & (np.maximum(o1, c1) <= c2 + 0.1 * b2) & bull & (c > (o2 + c2) / 2) & dn3
        P["evening_star"] = (c2 > o2) & long2 & star & (np.minimum(o1, c1) >= c2 - 0.1 * b2) & bear & (c < (o2 + c2) / 2) & up3
        inside = (np.maximum(o, c) <= np.maximum(o1, c1)) & (np.minimum(o, c) >= np.minimum(o1, c1)) & (body < 0.5 * b1)
        P["bullish_harami"] = inside & (c1 < o1) & long1 & bull & dn2
        P["bearish_harami"] = inside & (c1 > o1) & long1 & bear & up2
        P["piercing"] = (c1 < o1) & long1 & bull & (o < c1) & (c > (o1 + c1) / 2) & (c < o1) & dn2
        P["dark_cloud"] = (c1 > o1) & long1 & bear & (o > c1) & (c < (o1 + c1) / 2) & (c > o1) & up2
        full = (body >= 0.92 * r) & (body > avg_body * 1.3)
        P["bullish_marubozu"], P["bearish_marubozu"] = full & bull, full & bear
        P["spinning_top"] = (body > 0.08 * r) & (body <= 0.3 * r) & (up >= 0.25 * r) & (lo >= 0.25 * r) & real
        solid = body >= 0.55 * r
        s1, s2 = _nsh(solid.astype(float), 1) == 1, _nsh(solid.astype(float), 2) == 1
        P["three_white_soldiers"] = (bull & (c1 > o1) & (c2 > o2) & (c > c1) & (c1 > c2) & solid & s1 & s2
                                     & (o >= o1) & (o <= c1) & (o1 >= o2) & (o1 <= c2) & long_)
        P["three_black_crows"] = (bear & (c1 < o1) & (c2 < o2) & (c < c1) & (c1 < c2) & solid & s1 & s2
                                  & (o <= o1) & (o >= c1) & (o1 <= o2) & (o1 >= c2) & long_)
        P["tweezer_top"] = (np.abs(h - h1) <= 0.05 * avg_rng) & (c1 > o1) & bear & (body > 0.3 * r) & up2
        P["tweezer_bottom"] = (np.abs(l - l1) <= 0.05 * avg_rng) & (c1 < o1) & bull & (body > 0.3 * r) & dn2
        return {k: np.asarray(v, dtype=bool) for k, v in P.items()}


def _nsh(a, n):
    return _sh(a, n) if len(a) > n else np.full(a.shape, np.nan)


def on_frame(df) -> dict[str, np.ndarray]:
    return detect(df.open.values, df.high.values, df.low.values, df.close.values)


def last_patterns(df, bars=1) -> list[dict]:
    d = df.tail(60)
    out = []
    for k, v in on_frame(d).items():
        for i in np.flatnonzero(v[-bars:]):
            out.append(dict(key=k, name=META[k][0], bias=META[k][1], date=str(d.index[len(d) - bars + i].date())))
    return out


def outcomes(panel, horizons=(5, 10, 20), min_turnover=5e7) -> dict:
    """What happened after each pattern, across all liquid stocks, against the same stocks' baseline.

    Entry = next session's open (the first price a reader could actually get), exit = close h sessions later.
    Overlapping windows and shared market moves mean these samples are not independent.
    """
    o, h, l, c = (panel[k].values.astype(float) for k in ("open", "high", "low", "close"))
    liquid = (panel["turnover"].rolling(20).median().values > min_turnover) & (l > 0)
    det = detect(o, h, l, c)
    entry = np.full(o.shape, np.nan)
    entry[:-1] = o[1:]
    res, base, fwd = {}, {}, {}
    vol = panel["volume"].values / panel["volume"].rolling(20).mean().shift(1).values
    for hz in horizons:
        ex = np.full(c.shape, np.nan)
        ex[:-hz] = c[hz:]
        f = ex / entry - 1
        f[np.abs(f) > 0.8] = np.nan           # unadjusted demergers and similar breaks
        fwd[hz] = f
        b = f[liquid & ~np.isnan(f)]
        base[hz] = dict(mean=float(b.mean() * 100), up=float((b > 0).mean() * 100), n=int(b.size))
    for k, m in det.items():
        m = m & liquid
        row = {}
        for hz in horizons:
            x = fwd[hz][m & ~np.isnan(fwd[hz])]
            hv = fwd[hz][m & ~np.isnan(fwd[hz]) & (vol > 1.5)]
            if x.size < 30:
                row[hz] = dict(n=int(x.size))
                continue
            row[hz] = dict(n=int(x.size), mean=round(float(x.mean() * 100), 2), median=round(float(np.median(x) * 100), 2),
                           up=round(float((x > 0).mean() * 100), 1), edge=round(float(x.mean() * 100) - base[hz]["mean"], 2),
                           up_high_volume=round(float((hv > 0).mean() * 100), 1) if hv.size >= 30 else None,
                           n_high_volume=int(hv.size))
        res[k] = row
    return dict(patterns=res, baseline={k: {a: round(b, 2) for a, b in v.items()} for k, v in base.items()},
                since=str(panel["close"].index[0].date()), until=str(panel["close"].index[-1].date()), min_turnover=min_turnover)


def examples(panel, key: str, limit=6) -> list[dict]:
    """Recent real occurrences in liquid stocks, chosen by date only (never by whether they worked)."""
    o, h, l, c = (panel[k].values.astype(float) for k in ("open", "high", "low", "close"))
    liquid = panel["turnover"].rolling(20).median().values > 5e8
    m = detect(o, h, l, c)[key] & liquid
    m[:40] = False
    m[-6:] = False
    out, used = [], set()
    for i, j in sorted(np.argwhere(m).tolist(), key=lambda x: (-x[0], x[1])):
        if j in used:
            continue
        used.add(j)
        hz = min(10, len(c) - 1 - i)
        out.append(dict(symbol=str(panel["close"].columns[j]), date=str(panel["close"].index[i].date()),
                        after_pct=round((c[i + hz, j] / o[i + 1, j] - 1) * 100, 2) if not np.isnan(c[i + hz, j]) else None, days=hz))
        if len(out) >= limit:
            break
    return out
