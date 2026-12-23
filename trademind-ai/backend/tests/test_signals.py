"""Indicators against a plain-Python reference, candle patterns on drawn bars, and look-ahead checks."""
import numpy as np
import pandas as pd
import pytest

from app.engines import backtest as B
from app.engines import indicators as I
from app.engines import patterns as PT
from app.engines import strategies as S
from app.market import store


@pytest.fixture(scope="module")
def df():
    r = np.random.default_rng(3)
    c = 100 * np.exp(np.cumsum(r.normal(.0003, .015, 400)))
    o = c * (1 + r.normal(0, .004, 400))
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) * (1 + abs(r.normal(0, .004, 400))), low=np.minimum(o, c) * (1 - abs(r.normal(0, .004, 400))), close=c, volume=r.integers(1e5, 1e6, 400).astype(float)), pd.bdate_range("2025-01-01", periods=400))


def ref_wilder(x, n, first):
    out, v = {}, sum(x[first:first + n]) / n
    out[first + n - 1] = v
    for i in range(first + n, len(x)):
        v = (v * (n - 1) + x[i]) / n
        out[i] = v
    return out


def test_rsi_atr_reference(df):
    c = df.close.tolist()
    up = [0.0] + [max(b - a, 0) for a, b in zip(c, c[1:])]
    dn = [0.0] + [max(a - b, 0) for a, b in zip(c, c[1:])]
    u, d = ref_wilder(up, 14, 1), ref_wilder(dn, 14, 1)
    assert I.rsi(df.close).iloc[-1] == pytest.approx(100 - 100 / (1 + u[399] / d[399]), abs=1e-6)
    h, lo = df.high.tolist(), df.low.tolist()
    tr = [h[0] - lo[0]] + [max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, 400)]
    a = ref_wilder(tr, 14, 0)[399]
    assert I.atr(df).iloc[-1] == pytest.approx(a, rel=1e-6)


def test_ema_macd_bollinger_reference(df):
    c = df.close.tolist()

    def ema(x, n):
        v = sum(x[:n]) / n
        for y in x[n:]:
            v += (y - v) * 2 / (n + 1)
        return v
    assert I.ema(df.close, 20).iloc[-1] == pytest.approx(ema(c, 20), rel=1e-6)
    m = I.macd(df.close)
    line = m["macd"] if hasattr(m, "keys") else m[0]
    assert line.iloc[-1] == pytest.approx(ema(c, 12) - ema(c, 26), rel=1e-4)
    bb = I.bollinger(df.close)
    up = (bb.iloc[-1].max() if hasattr(bb, "iloc") else max(x.iloc[-1] for x in bb))
    w = c[-20:]
    mu = sum(w) / 20
    assert up == pytest.approx(mu + 2 * (sum((x - mu) ** 2 for x in w) / 20) ** .5, rel=1e-6)


@pytest.mark.parametrize("fn", [lambda d: I.rsi(d.close), lambda d: I.ema(d.close, 20), lambda d: I.atr(d), lambda d: I.obv(d), lambda d: I.vwap(d)])
def test_indicators_never_look_ahead(df, fn):
    a, b = fn(df), fn(df.iloc[:300])
    pd.testing.assert_series_equal(a.iloc[:300], b, check_names=False, check_freq=False)


def bars(tail, trend):
    """12 plain bars in a trend, then the pattern bars (o, h, l, c)."""
    out, p = [], 100.0
    for _ in range(12):
        n = p * (1 + trend)
        out.append((p, max(p, n) + .3, min(p, n) - .3, n))
        p = n
    return np.array(out + [tuple(p + x for x in t) for t in tail]).T


DOWN, UP = -.01, .01
CASES = [("hammer", [(0, .35, -3, .3)], DOWN), ("hanging_man", [(0, .35, -3, .3)], UP), ("shooting_star", [(0, 3, -.05, -.3)], UP), ("inverted_hammer", [(0, 3, -.05, .3)], DOWN),
         ("dragonfly_doji", [(0, .02, -3, .01)], DOWN), ("gravestone_doji", [(0, 3, -.02, .01)], UP), ("doji", [(0, 1.5, -1.5, .01)], UP),
         ("bullish_engulfing", [(0, .2, -1.2, -1), (-1.2, 1, -1.4, .8)], DOWN), ("bearish_engulfing", [(0, 1.2, -.2, 1), (1.2, 1.4, -1, -.8)], UP),
         ("morning_star", [(0, .2, -2.2, -2), (-2.3, -2.1, -2.6, -2.4), (-2.1, 0, -2.2, -.3)], DOWN), ("evening_star", [(0, 2.2, -.2, 2), (2.3, 2.6, 2.1, 2.4), (2.1, 2.2, -.2, .3)], UP),
         ("bullish_harami", [(0, .2, -2.2, -2), (-1.6, -.9, -1.8, -1)], DOWN), ("bearish_harami", [(0, 2.2, -.2, 2), (1.6, 1.8, .9, 1)], UP),
         ("piercing", [(0, .2, -2.2, -2), (-2.3, -.4, -2.5, -.6)], DOWN), ("dark_cloud", [(0, 2.2, -.2, 2), (2.3, 2.5, .4, .6)], UP),
         ("bullish_marubozu", [(0, 3.02, -.02, 3)], DOWN), ("bearish_marubozu", [(0, .02, -3.02, -3)], UP), ("spinning_top", [(0, 1.2, -1, .3)], UP),
         ("three_white_soldiers", [(0, 1.7, -.1, 1.6), (1, 2.9, .9, 2.8), (2.2, 4.1, 2.1, 4)], DOWN), ("three_black_crows", [(0, .1, -1.7, -1.6), (-1, -.9, -2.9, -2.8), (-2.2, -2.1, -4.1, -4)], UP),
         ("tweezer_top", [(0, 1.5, -.1, 1.2), (1.2, 1.5, -.2, 0)], UP), ("tweezer_bottom", [(0, .1, -1.5, -1.2), (-1.2, .2, -1.5, 0)], DOWN)]


@pytest.mark.parametrize("key,tail,trend", CASES, ids=[c[0] for c in CASES])
def test_pattern(key, tail, trend):
    assert PT.detect(*bars(tail, trend))[key][-1]


@pytest.mark.parametrize("key,tail,trend", [c for c in CASES if c[0] in ("hammer", "shooting_star", "bullish_engulfing", "evening_star")], ids=lambda x: x if isinstance(x, str) else "")
def test_pattern_needs_its_trend(key, tail, trend):
    assert not PT.detect(*bars(tail, -trend))[key][-1]


def test_patterns_never_look_ahead(df):
    a, b = PT.on_frame(df), PT.on_frame(df.iloc[:250])
    for k in a:
        assert (a[k][:250] == b[k]).all(), k


# ---------- backtester ----------
def P0(o, h, lo, c, v=1e7):
    ix = pd.bdate_range("2025-01-01", periods=len(c))
    f = lambda x: pd.DataFrame({"X": np.asarray(x, float)}, ix)  # noqa: E731
    return dict(open=f(o), high=f(h), low=f(lo), close=f(c), volume=f([v] * len(c)), turnover=f(np.asarray(c, float) * v))


def test_signal_fills_next_open_and_gap_stop():
    n = 40
    o, c = [100.0] * n, [100.0] * n
    h, lo = [101.0] * n, [99.5] * n
    o[11] = 102.0
    h[11] = 103.0
    c[11:20] = [102.0] * 9
    o[12:20] = [102.0] * 8
    h[12:20] = [103] * 8
    lo[11:20] = [101.5] * 9
    o[20], h[20], lo[20], c[20] = 80, 81, 79, 80           # gap far below the stop
    P = P0(o, h, lo, c)
    E, X, R = (np.zeros((n, 1), bool), np.zeros((n, 1), bool), np.zeros((n, 1)))
    E[10, 0] = True
    r = B.run(P, pd.DataFrame(True, P["close"].index, ["X"]), "ma_cross", S.defaults("ma_cross"), dict(slippage_pct=0, stop_pct=10), sig=(E, X, R))
    tr = (r["trades"] if isinstance(r, dict) else r[1])[0]
    assert tr["buy"] == 102.0 and tr["entry"] == str(P["close"].index[11].date())
    assert tr["sell"] == 80.0 and "Gap" in tr["why"]       # filled at the open, not at the flattering stop price


def test_strategy_signals_never_look_ahead(df):
    d = df.assign(turnover=df.close * df.volume)
    for k in S.TEMPLATES:
        if k in ("buy_hold", "momentum", "dividend"):
            continue
        prm = S.defaults(k) if k != "custom" else dict(entry=[dict(left=dict(ind="close"), op=">", right=dict(ind="sma", n=20))], exit=[dict(left=dict(ind="close"), op="<", right=dict(ind="sma", n=20))])
        full, cut = S.signals(k, d, prm), S.signals(k, d.iloc[:320], prm)
        for a, b in zip(full[:2], cut[:2]):
            assert (a.values[:320] == b.values).all(), k


def test_backtest_result_is_the_same_when_future_is_removed(db):
    pn = store.panel(db)
    ix = pn["close"].index
    a = B.prepare(pn, ["AAA", "BBB"], start=ix[300], end=ix[500])
    prm = S.defaults("ma_cross")
    r1, r2 = (B.run(*B.prepare(pn, ["AAA", "BBB"], start=ix[300], end=ix[e]), "ma_cross", prm, start=ix[300]) for e in (500, 650))
    t1, t2 = (r["trades"] if isinstance(r, dict) else r[1] for r in (r1, r2))
    assert len(a[0]["close"]) and t1 == [t for t in t2 if t["exit"] <= str(ix[500].date())]


def test_martingale_is_not_offered():
    assert not any("martingale" in (k + v["name"]).lower() for k, v in S.TEMPLATES.items())
