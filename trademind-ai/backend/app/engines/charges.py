"""Indian equity transaction charges, exact decimal arithmetic.

Rates checked on 23-Dec-2026 against zerodha.com/charges (NSE equity). Other brokers differ in brokerage and
DP charges, so the user can override every rate in Settings.
"""
from decimal import ROUND_HALF_UP, Decimal as D

P2 = D("0.01")
DEFAULT = {
    "brokerage_delivery_pct": "0", "brokerage_intraday_pct": "0.03", "brokerage_cap": "20",
    "stt_delivery_pct": "0.1", "stt_intraday_sell_pct": "0.025",
    "exchange_nse_pct": "0.00307", "exchange_bse_pct": "0.00375",
    "sebi_pct": "0.0001", "stamp_delivery_buy_pct": "0.015", "stamp_intraday_buy_pct": "0.003",
    "gst_pct": "18", "dp_sell_flat": "15.34",
    "fo_option_brokerage": "20", "fo_option_stt_sell_pct": "0.15", "fo_option_exchange_pct": "0.03553", "fo_option_exchange_bse_pct": "0.0325", "fo_option_stamp_buy_pct": "0.003", "fo_exercise_stt_pct": "0.15",
    "fo_future_brokerage_pct": "0.03", "fo_future_stt_sell_pct": "0.05", "fo_future_exchange_pct": "0.00183", "fo_future_stamp_buy_pct": "0.002",
}
SOURCE = "Zerodha charge list (equity and F&O), checked 23-Dec-2026. DP charge per scrip per sell day varies by broker."


def r2(x) -> D:
    return D(x).quantize(P2, ROUND_HALF_UP)


def compute(side: str, qty, price, intraday=False, exchange="NSE", rates: dict | None = None, dp=True) -> dict:
    r = {k: D(str(v)) for k, v in (DEFAULT | (rates or {})).items()}
    val = D(str(qty)) * D(str(price))
    pct = lambda k: val * r[k] / 100  # noqa: E731
    sell = side == "SELL"
    if intraday:
        brk = min(pct("brokerage_intraday_pct"), r["brokerage_cap"])
        stt = pct("stt_intraday_sell_pct") if sell else D(0)
        stamp = D(0) if sell else pct("stamp_intraday_buy_pct")
    else:
        brk = min(pct("brokerage_delivery_pct"), r["brokerage_cap"])
        stt = pct("stt_delivery_pct")
        stamp = D(0) if sell else pct("stamp_delivery_buy_pct")
    exc = pct("exchange_bse_pct" if exchange == "BSE" else "exchange_nse_pct")
    sebi = pct("sebi_pct")
    gst = (brk + exc + sebi) * r["gst_pct"] / 100
    dpc = r["dp_sell_flat"] if sell and not intraday and dp and val > 0 else D(0)
    out = dict(brokerage=r2(brk), stt=r2(stt), exchange=r2(exc), sebi=r2(sebi), stamp=r2(stamp), gst=r2(gst), dp=r2(dpc))
    out["total"] = sum(out.values(), D(0))
    return out
