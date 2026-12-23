"""Charges, FIFO, XIRR, equity curve and calculators against hand-worked or independent figures."""
from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace as N

import numpy as np
import pandas as pd
import pytest

from app.engines import backtest as B
from app.engines import finance as F
from app.engines import portfolio as P
from app.engines.charges import compute


def T(side, qty, price, d, sym="X", ch="0", **k):
    return N(symbol=sym, side=side, qty=D(str(qty)), price=D(str(price)), date=d, time=k.get("time"), exchange="NSE", charges=None if ch is None else D(ch), brokerage=D(0) if ch is not None else None, strategy=k.get("strategy"))


D1, D2, D3 = date(2026, 1, 5), date(2026, 2, 5), date(2026, 3, 5)


def test_delivery_charges_by_hand():
    b = compute("BUY", 100, "1000")            # Rs 1,00,000
    assert b["stt"] == D("100.00") and b["stamp"] == D("15.00") and b["exchange"] == D("3.07") and b["sebi"] == D("0.10")
    assert b["gst"] == D("0.57") and b["dp"] == 0 and b["brokerage"] == 0 and b["total"] == D("118.74")
    s = compute("SELL", 100, "1000")
    assert s["stamp"] == 0 and s["dp"] == D("15.34") and s["total"] == D("119.08")


def test_intraday_charges_and_brokerage_cap():
    b = compute("BUY", 1000, "1000", intraday=True)
    assert b["brokerage"] == D("20.00") and b["stt"] == 0 and b["stamp"] == D("30.00")
    s = compute("SELL", 10, "1000", intraday=True)
    assert s["brokerage"] == D("3.00") and s["stt"] == D("2.50") and s["dp"] == 0


@pytest.mark.parametrize("side", ["BUY", "SELL"])
@pytest.mark.parametrize("val", [999, 25_000, 1_234_567])
def test_backtest_cost_mirror(side, val):
    assert abs(B.cost(side, val) - float(compute(side, 1, val)["total"])) < .03      # rounding of six components


def test_fifo_and_partial_sale():
    b = P.build_book([T("BUY", 10, 100, D1), T("BUY", 10, 120, D2), T("SELL", 15, 150, D3)])
    assert [(c["qty"], c["gross"]) for c in b.closed] == [(10, 500), (5, 150)]
    assert b.lots["X"][0].qty == 5 and b.lots["X"][0].price == 120


def test_intraday_matched_before_delivery():
    b = P.build_book([T("BUY", 10, 100, D1), T("BUY", 5, 200, D2, time="09:20:00"), T("SELL", 5, 210, D2, time="15:00:00")])
    assert b.closed[0]["kind"] == "intraday" and b.closed[0]["gross"] == 50 and b.lots["X"][0].qty == 10


def test_split_keeps_cost():
    b = P.build_book([T("BUY", 10, 1000, D1), T("SELL", 25, 250, D3)], {"X": [(D2, .2)]})
    assert b.closed[0]["gross"] == 25 * (250 - 200) and b.lots["X"][0].qty == 25 and b.lots["X"][0].price == 200


def test_unmatched_sale_is_not_profit():
    b = P.build_book([T("SELL", 5, 500, D1)])
    assert not b.closed and b.unmatched[0]["qty"] == 5


def test_no_float_drift():
    ts = [T("BUY", 1, "0.1", D1 + timedelta(days=i)) for i in range(30)] + [T("SELL", 30, "0.3", D3)]
    assert sum(c["gross"] for c in P.build_book(ts).closed) == D("6.0")


def test_xirr():
    y = date(2025, 1, 1)
    assert P.xirr([(y, -100), (y + timedelta(days=365), 110)]) == pytest.approx(.10, abs=1e-6)
    # reference: Microsoft's documented XIRR example, 37.34 %
    ms = [(date(2008, 1, 1), -10000), (date(2008, 3, 1), 2750), (date(2008, 10, 30), 4250), (date(2009, 2, 15), 3250), (date(2009, 4, 1), 2750)]
    assert P.xirr(ms) == pytest.approx(.373362535, abs=1e-6)
    assert P.xirr([(y, -100)]) is None and P.xirr([(y, -100), (y + timedelta(days=5), 101)]) is None


def test_deposit_is_never_profit():
    cal = pd.bdate_range("2026-01-05", "2026-02-27")
    px = {"X": pd.Series(100.0, cal)}
    b = P.build_book([T("BUY", 10, 100, D1)])
    cf = [N(date=D1, kind="deposit", amount=D(5000)), N(date=D2, kind="deposit", amount=D(50000)), N(date=date(2026, 2, 20), kind="withdrawal", amount=D(20000))]
    eq = P.equity_series(b, px, cal, cf)
    assert eq.attrs["mode"] == "cash" and eq.pnl.abs().max() < 1e-6
    assert eq["index"].iloc[-1] == pytest.approx(eq["index"].iloc[0], abs=1e-9)


def test_equity_reconciles_with_book():
    rng, cal = np.random.default_rng(1), pd.bdate_range("2026-01-05", "2026-03-31")
    px = pd.Series(np.round(100 * np.exp(np.cumsum(rng.normal(0, .02, len(cal)))), 2), cal)
    ts = [T("BUY", 10, 101, D1, ch="5"), T("BUY", 7, 99, D2, ch="4"), T("SELL", 12, 105, D3, ch="6")]
    b = P.build_book(ts)
    eq = P.equity_series(b, {"X": px}, cal)
    lots = b.lots["X"]
    unreal = sum(float(x.qty) * px.iloc[-1] - float(x.qty * x.price) for x in lots)
    gross = float(sum(c["gross"] for c in b.closed))
    assert eq.pnl.sum() == pytest.approx(gross + unreal - 15, abs=1e-6)


def test_trip_stats_and_concentration():
    s = P.trip_stats([dict(net=D(300)), dict(net=D(-100)), dict(net=D(-100))])
    assert s["win_rate"] == 33.3 and s["profit_factor"] == 1.5 and s["expectancy"] == D("33.33")
    assert P.trip_stats([])["win_rate"] is None
    assert P.concentration([.25] * 4)["effective"] == 4


def test_calculators():
    e = F.emi(1_000_000, 10, 120)
    assert float(e["emi"]) == pytest.approx(13215.07, abs=.02)
    assert float(F.compound(100, 10, 2)["value"]) == pytest.approx(121)
    m = 12
    r = 1.12 ** (1 / m) - 1
    brute = 0.0
    for _ in range(24):
        brute = (brute + 1000) * (1 + r)
    got = float(F.sip(1000, 12, 2)["value"])
    nominal = 0.0
    for _ in range(24):
        nominal = (nominal + 1000) * 1.01
    assert min(abs(got - brute), abs(got - nominal)) < 1
    p = F.prepayment(1_000_000, 10, 120, extra=5000)
    assert p["months_saved"] > 0 and p["interest_saved"] > 0
    need = float(F.needed_sip(1_000_000, 10, 5)["monthly"])
    assert float(F.sip(need, 10, 5)["value"]) == pytest.approx(1_000_000, rel=.002)
    with pytest.raises(ValueError):
        F.emi(100, 10, 0)


def test_position_size():
    r = F.position_size(100000, 100, 95, 1000, 115)
    assert r["est_loss"] <= 1000 and 150 < r["qty"] <= 200 and r["rr"] < 3
    assert F.position_size(100000, 100, 99, 1000, max_position_pct=20)["qty"] <= 200
