"""Futures & options book: FIFO in both directions, expiry settlement, charges. Tracking only, never a recommendation."""
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal as D

from .charges import DEFAULT, r2

Z = D(0)
MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
_M = re.compile(rf"^(.+?)(\d\d)({'|'.join(MON)})(?:(FUT)|(\d+(?:\.\d+)?)(CE|PE))$")
_W = re.compile(r"^(.+?)(\d\d)([1-9OND])(\d\d)(\d+(?:\.\d+)?)(CE|PE)$")


def parse_name(s: str) -> dict | None:
    """Exchange contract name -> parts. Monthly names carry only month and year, so their expiry stays None here."""
    s = re.sub(r"\s+", "", s.upper())
    s = re.sub(r"^(NFO|BFO|NSE|BSE)[:_]", "", s)
    if m := _M.match(s):
        return dict(contract=s, underlying=m[1], expiry=None, month=(2000 + int(m[2]), MON.index(m[3]) + 1), strike=D(m[5]) if m[5] else None, opt=m[6])
    if m := _W.match(s):
        mo = {"O": 10, "N": 11, "D": 12}.get(m[3]) or int(m[3])
        try:
            d = date(2000 + int(m[2]), mo, int(m[4]))
        except ValueError:
            return None
        return dict(contract=s, underlying=m[1], expiry=d, month=(d.year, d.month), strike=D(m[5]), opt=m[6])
    return None


def charge(opt, side, qty, price, exchange="NSE", rates=None, first=True) -> D:
    """Estimate for one fill. `first` is False for later fills of the same order, so flat brokerage is counted once."""
    r = {k: D(str(v)) for k, v in (DEFAULT | (rates or {})).items()}
    val = qty * price
    p = lambda k: val * r[k] / 100  # noqa: E731
    if opt:
        brk = r["fo_option_brokerage"] if first else Z
        stt, exc, stamp = p("fo_option_stt_sell_pct"), p("fo_option_exchange_bse_pct" if exchange == "BSE" else "fo_option_exchange_pct"), p("fo_option_stamp_buy_pct")
    else:
        brk = min(p("fo_future_brokerage_pct"), r["brokerage_cap"])
        stt, exc, stamp = p("fo_future_stt_sell_pct"), Z if exchange == "BSE" else p("fo_future_exchange_pct"), p("fo_future_stamp_buy_pct")
    sebi = p("sebi_pct")
    return r2(brk) + r2(stt if side == "SELL" else Z) + r2(exc) + r2(sebi) + r2(stamp if side == "BUY" else Z) + r2((brk + exc + sebi) * r["gst_pct"] / 100)


def build(trades, prices: dict, today: date, rates=None) -> dict:
    """prices: contract -> list of FoPrice rows, oldest first. A contract without a price keeps an unknown value, not zero."""
    by = defaultdict(list)
    for t in trades:
        by[t.contract].append(t)
    openp, closed, warn, est, total_ch = [], [], [], Z, Z
    exr = D(str((DEFAULT | (rates or {}))["fo_exercise_stt_pct"]))
    for c, ts in sorted(by.items()):
        ts.sort(key=lambda t: (t.date, t.time or "", t.id or 0))
        lots, seen = [], set()                  # lot: [signed qty, price, charge per unit, date]
        a = ts[0]

        def close(q, px, ch_unit, d, how):
            """Close q units (positive number) of the oldest lots at px."""
            while q > 0:
                l = lots[0]
                n = min(q, abs(l[0]))
                sg = 1 if l[0] > 0 else -1
                g, ch = (px - l[1]) * n * sg, (l[2] + ch_unit) * n
                closed.append(dict(contract=c, underlying=a.underlying, expiry=a.expiry, opt=a.opt, strike=a.strike, direction="long" if sg > 0 else "short", qty=n, open_date=l[3], close_date=d, open=l[1], close=px, gross=r2(g), charges=r2(ch), net=r2(g - ch), how=how))
                l[0] -= n * sg
                q -= n
                if l[0] == 0:
                    lots.pop(0)
        for t in ts:
            if t.charges is None:
                k = t.order_id or (t.date, t.time, t.side)
                ch = charge(t.opt, t.side, t.qty, t.price, t.exchange, rates, k not in seen)
                seen.add(k)
                est += ch
            else:
                ch = t.charges
            total_ch += ch
            sg, q = (1 if t.side == "BUY" else -1), t.qty
            held = sum((x[0] for x in lots), Z)
            if held * sg < 0:
                n = min(q, abs(held))
                close(n, t.price, ch / t.qty, t.date, "trade")
                q -= n
            if q > 0:
                lots.append([q * sg, t.price, ch / t.qty, t.date])
        if not lots:
            continue
        ps = prices.get(c, [])
        last = ps[-1] if ps else None
        x = next((p for p in ps if p.date == a.expiry), None)
        net = sum((l[0] for l in lots), Z)
        if x and x.settle is not None:             # the exchange's final settlement value of the underlying on expiry day
            fs = D(str(x.settle))
            px = max(Z, fs - a.strike if a.opt == "CE" else a.strike - fs) if a.opt else fs
            ex_stt = r2(px * net * exr / 100) if a.opt and net > 0 else Z
            total_ch += ex_stt
            est += ex_stt
            close(abs(net), px, ex_stt / abs(net), a.expiry, "expiry")
            continue
        avg = sum((l[0] * l[1] for l in lots), Z) / net
        lp = None if last is None or last.close is None else D(str(last.close))
        if a.expiry < today:
            warn.append(f"{c} expire ho chuka hai par settlement price abhi nahi mila, isliye final P&L nahi dikhaya.")
        mtm = None if lp is None else r2((lp - avg) * net)
        lot = last.lot if last else None
        spot = D(str(last.spot)) if last and last.spot else None
        risk = "Futures: loss ki seema nahi, roz MTM settle hota hai." if not a.opt else "Short option: premium seemit, loss bahut bada ho sakta hai." if net < 0 else "Long option: poora premium doob sakta hai."
        openp.append(dict(contract=c, underlying=a.underlying, exchange=a.exchange, expiry=a.expiry, days_left=(a.expiry - today).days, strike=a.strike, opt=a.opt, qty=net, lots=float(net / lot) if lot else None, lot=lot, avg=r2(avg), price=lp, price_date=last.date if last else None, spot=spot,
                          pnl=mtm, premium=r2(abs(net) * avg) if a.opt else None, exposure=r2(abs(net) * (spot if spot else avg if not a.opt else a.strike)), max_loss=r2(net * avg) if a.opt and net > 0 else None, risk=risk))
    miss = [p["contract"] for p in openp if p["price"] is None and p["expiry"] >= today]
    if miss:
        warn.append(f"In contracts ka price abhi nahi mila: {', '.join(miss[:5])}.")
    if est:
        warn.append(f"₹{est:,.2f} F&O charges estimate hain (current rates se).")
    gross, net_ = sum((x["gross"] for x in closed), Z), sum((x["net"] for x in closed), Z)
    known = [p["pnl"] for p in openp if p["pnl"] is not None]
    fy = defaultdict(lambda: Z)
    for x in closed:
        fy[f"FY{(x['close_date'].year + (x['close_date'].month >= 4)) % 100:02d}"] += x["net"]
    wins = [x for x in closed if x["net"] > 0]
    return dict(open=openp, closed=sorted(closed, key=lambda x: (x["close_date"], x["contract"]), reverse=True), warnings=warn,
                totals=dict(realised=r2(gross), net=r2(net_), charges=r2(total_ch), mtm=r2(sum(known, Z)) if known and len(known) == len(openp) else None if openp else Z, exposure=r2(sum((p["exposure"] for p in openp), Z)), count=len(closed), win_rate=round(len(wins) / len(closed) * 100, 1) if closed else None),
                by_year=[dict(fy=k, net=r2(v)) for k, v in sorted(fy.items())])
