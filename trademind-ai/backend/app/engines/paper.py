"""Paper trading. Virtual money only: this module has no code path to any broker.

It advances one completed session at a time using official end-of-day bars: orders made after a close fill in the
next session, stops are checked against that session's range, and gaps fill at the open.
"""
from datetime import date
from decimal import ROUND_DOWN, Decimal as D

import numpy as np
import pandas as pd
from sqlalchemy import select

from ..market import store
from ..models import CorpAction, IndexPrice, Instrument, PaperAccount, PaperEquity, PaperOrder, PaperPosition
from . import backtest as B
from . import strategies as S
from .charges import compute, r2

CONTROLS = dict(max_daily_loss_pct=2.0, max_position_pct=15.0, max_positions=8, max_trades_day=5, max_sector_pct=35.0, consec_loss_limit=4,
                cooldown_days=3, risk_pct=1.0, stop_pct=8.0, trail_pct=0.0, target_pct=0.0, vix_max=28.0, emergency_stop=False, max_volume_pct=1.0)
LIMITS = dict(max_daily_loss_pct=(.1, 20), max_position_pct=(1, 100), max_positions=(1, 50), max_trades_day=(1, 50), max_sector_pct=(5, 100), consec_loss_limit=(1, 50),
              cooldown_days=(0, 60), risk_pct=(.05, 10), stop_pct=(.5, 50), trail_pct=(0, 50), target_pct=(0, 500), vix_max=(5, 100), max_volume_pct=(.01, 10))


def clean_controls(c):
    out = dict(CONTROLS)
    for k, v in (c or {}).items():
        if k == "emergency_stop":
            out[k] = bool(v)
        elif k in LIMITS:
            lo, hi = LIMITS[k]
            if not lo <= float(v) <= hi:
                raise ValueError(f"{k} {lo} se {hi} ke beech hona chahiye")
            out[k] = type(CONTROLS[k])(v)
    return out


def half_spread_pct(turnover: float) -> float:
    """Modelled, not observed: EOD files carry no bid/ask, so the spread is assumed from traded value."""
    cr = turnover / 1e7
    return .02 if cr > 100 else .05 if cr > 10 else .15 if cr > 1 else .5


class Engine:
    def __init__(self, db, acc: PaperAccount):
        self.db, self.acc, self.c = db, acc, clean_controls(acc.controls)
        self.ind = dict(db.execute(select(Instrument.symbol, Instrument.industry)).all())
        self._sig = None

    # -- data --
    def bar(self, sym, d):
        h = store.raw_history(self.db, sym)
        ts = pd.Timestamp(d)
        return h.loc[ts] if ts in h.index else None

    def last_close(self, sym, d) -> D | None:
        h = store.raw_history(self.db, sym)
        h = h[h.index <= pd.Timestamp(d)]
        return D(str(h.close.iloc[-1])) if len(h) else None

    def positions(self):
        return {p.symbol: p for p in self.db.scalars(select(PaperPosition).where(PaperPosition.account_id == self.acc.id))}

    def equity(self, d):
        return self.acc.cash + sum((p.qty * (self.last_close(p.symbol, d) or p.avg) for p in self.positions().values()), D(0))

    # -- one session --
    def step(self, d: date):
        db, acc, st = self.db, self.acc, dict(self.acc.state or {})
        st.setdefault("consec", 0)
        prev_eq = D(st.get("equity", str(acc.capital)))
        self.day_trades = 0
        self._splits(d)
        for o in db.scalars(select(PaperOrder).where(PaperOrder.account_id == acc.id, PaperOrder.status == "pending", PaperOrder.placed < d).order_by(
                PaperOrder.side.desc(), PaperOrder.id)):      # sells first: they free cash
            self._try_fill(o, d, st)
        db.flush()
        for p in list(self.positions().values()):
            self._protect(p, d, st)
        db.flush()
        eq = self.equity(d)
        if prev_eq and (eq / prev_eq - 1) * 100 <= -D(str(self.c["max_daily_loss_pct"])):
            self._cool(st, d, f"Daily virtual loss limit hit ({(eq / prev_eq - 1) * 100:.1f}%)")
        st["equity"] = str(r2(eq))
        db.merge(PaperEquity(account_id=acc.id, date=d, equity=r2(eq), cash=r2(acc.cash)))
        acc.last_date, acc.state = d, st
        if acc.strategy and acc.active:
            self._decide(d, st)
        db.flush()

    def _cool(self, st, d, why):
        st["cooldown_until"] = str((pd.Timestamp(d) + pd.tseries.offsets.BDay(self.c["cooldown_days"])).date())
        st["cooldown_reason"] = why

    def blocked(self, d, st) -> str | None:
        if self.c["emergency_stop"]:
            return "Emergency stop on hai"
        if st.get("cooldown_until") and str(d) <= st["cooldown_until"]:
            return f"Cooldown {st['cooldown_until']} tak: {st.get('cooldown_reason')}"
        v = self.db.get(IndexPrice, ("INDIA VIX", d))
        if v and v.close > self.c["vix_max"]:
            return f"No-trade condition: India VIX {v.close:.1f} limit {self.c['vix_max']} se upar"
        return None

    def _splits(self, d):
        for p in self.positions().values():
            k = 1.0
            for a in self.db.scalars(select(CorpAction).where(CorpAction.symbol == p.symbol, CorpAction.ex_date == d, CorpAction.factor.is_not(None))):
                k *= a.factor
            b, pc = self.bar(p.symbol, d), self.last_close(p.symbol, d - pd.Timedelta(days=1))
            if k < 1 and b is not None and pc and abs(np.log(b.open / float(pc) / k)) < .25:
                q = D(p.qty) / D(repr(k))
                near = q.to_integral_value()
                q = near if abs(q - near) < D("0.001") else q
                n = int(q.to_integral_value(ROUND_DOWN))
                self.acc.cash += r2((q - n) * D(str(b.open)))
                kd = D(repr(k))
                p.qty, p.avg = n, p.avg * kd
                p.stop, p.target = (x * kd if x else None for x in (p.stop, p.target))
                p.reason += f" | {d}: split/bonus adjust ×{1 / k:.4g}"

    def _reject(self, o, d, why):
        o.status, o.reject, o.filled = "rejected", why, d

    def _try_fill(self, o, d, st):
        b = self.bar(o.symbol, d)
        if b is None:
            if (pd.Timestamp(d) - pd.Timestamp(o.placed)).days > 7:
                self._reject(o, d, "7 din se is stock mein trade nahi hua")
            return
        op, hi, lo = (D(str(x)) for x in (b.open, b.high, b.low))
        if hi == lo:
            return self._reject(o, d, "Price ek hi level par lock tha (circuit): order fill nahi maana gaya")
        buy = o.side == "BUY"
        px = op
        if o.kind == "LIMIT":
            if (lo >= o.limit_price) if buy else (hi <= o.limit_price):   # must trade THROUGH the limit, a touch is not a fill
                if (pd.Timestamp(d) - pd.Timestamp(o.placed)).days >= 7:
                    self._reject(o, d, "Limit price 1 hafte mein nahi mila, order expire")
                return
            px = min(op, o.limit_price) if buy else max(op, o.limit_price)
        elif o.kind == "SL":
            if (hi < o.limit_price) if buy else (lo > o.limit_price):
                return
            px = max(op, o.limit_price) if buy else min(op, o.limit_price)
        med = float(store.raw_history(self.db, o.symbol).turnover[lambda s: s.index < pd.Timestamp(d)].tail(20).median() or 0)
        slip = D(str((half_spread_pct(med) + .05) / 100)) if o.kind != "LIMIT" else D(0)
        fill = r2(px * (1 + slip if buy else 1 - slip))
        pos = self.positions().get(o.symbol)
        if buy:
            if why := self.blocked(d, st):
                return self._reject(o, d, why)
            if self.day_trades >= self.c["max_trades_day"]:
                return self._reject(o, d, "Din ki max trades limit poori")
            if pos and fill < pos.avg:
                return self._reject(o, d, "Averaging down allowed nahi: ye position abhi loss mein hai")
            if not pos and len(self.positions()) >= self.c["max_positions"]:
                return self._reject(o, d, "Max positions limit poori")
            if o.stop and fill <= o.stop:
                return self._reject(o, d, "Open price stop-loss ke neeche tha: setup invalid")
            eq = self.equity(d)
            held = pos.qty * fill if pos else D(0)
            q = min(o.qty, int((eq * D(str(self.c["max_position_pct"])) / 100 - held) / fill))
            sec = self.ind.get(o.symbol) or "Unknown"
            used = sum((p.qty * (self.last_close(s, d) or p.avg) for s, p in self.positions().items() if (self.ind.get(s) or "Unknown") == sec), D(0))
            q = min(q, int((eq * D(str(self.c["max_sector_pct"])) / 100 - used) / fill))
            if q < 1:
                return self._reject(o, d, f"Position/sector limit ({sec}) ki wajah se jagah nahi")
            avgv = store.raw_history(self.db, o.symbol).volume[lambda s: s.index < pd.Timestamp(d)].tail(20).mean()
            q = min(q, int((avgv if avgv == avgv else 0) * self.c["max_volume_pct"] / 100))
            if q < 1:
                return self._reject(o, d, "Liquidity bahut kam: average volume ke limit se bada order")
            ch = compute("BUY", q, fill)["total"]
            while q > 0 and q * fill + ch > self.acc.cash:
                q = min(q - 1, int((self.acc.cash - ch) / fill))
                ch = compute("BUY", max(q, 0), fill)["total"]
            if q < 1:
                return self._reject(o, d, "Virtual cash kam hai (leverage allowed nahi)")
            tot = q * fill + ch
            self.acc.cash -= tot
            stop = o.stop or (r2(fill * (1 - D(str(self.c["stop_pct"])) / 100)) if o.stop is None else None)
            if pos:
                pos.avg = (pos.avg * pos.qty + fill * q) / (pos.qty + q)
                pos.qty += q
                pos.cost += tot
                pos.stop = max(filter(None, (pos.stop, stop)), default=None)
            else:
                self.db.add(PaperPosition(account_id=self.acc.id, symbol=o.symbol, qty=q, avg=fill, cost=tot, stop=stop, target=o.target, trail_pct=o.trail_pct,
                                          opened=d, reason=o.reason))
            if q < o.qty:
                o.reject = f"Partial: {o.qty} mein se {q} (limits/liquidity/cash)"
            o.qty = q
            self.day_trades += 1
        else:
            if not pos:
                return self._reject(o, d, "Bechne ke liye position nahi hai (short selling off)")
            q = min(o.qty, pos.qty)
            o.qty = q
            ch, o.pnl = self._exit(pos, q, fill, st, d)
        o.status, o.filled, o.fill_price, o.charges, o.slippage = "filled", d, fill, ch, r2(abs(fill - px) * o.qty)

    def _exit(self, pos, q, fill, st, d):
        ch = compute("SELL", q, fill)["total"]
        part = pos.cost * q / pos.qty
        net = r2(q * fill - ch - part)
        self.acc.cash += q * fill - ch
        pos.cost -= part
        pos.qty -= q
        if pos.qty == 0:
            self.db.delete(pos)
            self.db.flush()
        st["consec"] = st["consec"] + 1 if net < 0 else 0
        if st["consec"] >= self.c["consec_loss_limit"]:
            self._cool(st, d, f"{st['consec']} lagatar loss")
            st["consec"] = 0
        return ch, net

    def _protect(self, p, d, st):
        b = self.bar(p.symbol, d)
        if b is None or b.high == b.low:
            return
        op, hi, lo = (D(str(x)) for x in (b.open, b.high, b.low))
        new = p.opened == d
        px = why = None
        if p.stop and lo <= p.stop:                      # if both stop and target were touched, assume the stop came first
            gap = op < p.stop and not new
            px, why = (op if gap else p.stop), ("Gap-down: stop se neeche khula, open price par exit" if gap else "Stop-loss hit")
        elif p.target and hi >= p.target:
            px, why = (max(op, p.target) if not new else p.target), "Target hit"
        if px:
            med = float(b.turnover)
            sl = D(str((half_spread_pct(med) + .05) / 100)) if "Target" not in why else D(0)
            fill, q = r2(px * (1 - sl)), p.qty
            ch, net = self._exit(p, q, fill, st, d)
            self.db.add(PaperOrder(account_id=self.acc.id, symbol=p.symbol, side="SELL", kind="SL" if "Target" not in why else "LIMIT", qty=q, limit_price=p.stop if "Target" not in why else p.target,
                                   status="filled", reason=why, placed=d, filled=d, fill_price=fill, charges=ch, slippage=r2(abs(px - fill) * q), pnl=net))
        elif p.trail_pct:
            p.stop = max(p.stop or D(0), r2(hi * (1 - p.trail_pct / 100)))

    # -- strategy decisions for the next session --
    def _signals(self):
        if self._sig is None:
            s = self.acc.strategy
            u = s.get("universe") or {}
            P, mask = B.prepare(store.panel(self.db), u.get("symbols") or None, int(u.get("size", 50)), start=self.acc.started)
            div = None
            if s["key"] == "dividend":
                div = [(a.symbol, a.ex_date, a.amount) for a in store.dividends(self.db, CorpAction.amount.is_not(None))]
            self._sig = (P["close"].index, list(P["close"].columns), B.compute_signals(P, mask, s["key"], S.clean_params(s["key"], s.get("params")), div), P, mask)
        return self._sig

    def _decide(self, d, st):
        ix, cols, sig, P, mask = self._signals()
        ts = pd.Timestamp(d)
        if ts not in ix:
            return
        i, s = ix.get_loc(ts), self.acc.strategy
        pos, name = self.positions(), S.TEMPLATES[s["key"]]["name"]
        if s["key"] == "buy_hold":
            exits, cand = {}, [] if pos or st.get("bh_done") else [c for c in cols if mask[c].iloc[i]][:self.c["max_positions"]]
            st["bh_done"] = True
        elif isinstance(sig, dict):
            if ts not in sig:
                return
            exits, cand = {x: "Rebalance: ab top list mein nahi" for x in pos if x not in sig[ts]}, [x for x in sig[ts] if x not in pos]
        else:
            E, X, R = sig
            exits = {x: f"{name}: exit signal" for x in pos if x in cols and X[i, cols.index(x)]}
            cand = [cols[j] for j in sorted(np.flatnonzero(E[i]), key=lambda j: -R[i, j]) if cols[j] not in pos]
        for x, why in exits.items():
            self.db.add(PaperOrder(account_id=self.acc.id, symbol=x, side="SELL", kind="MARKET", qty=pos[x].qty, placed=d, reason=why))
        if self.blocked(d, st):
            st["note"] = self.blocked(d, st)
            self.acc.state = dict(st)
            return
        free = self.c["max_positions"] - len(pos) + len(exits)
        eq = self.equity(d)
        for x in cand[:max(0, min(free, self.c["max_trades_day"]))]:
            px = self.last_close(x, d)
            stop = r2(px * (1 - D(str(self.c["stop_pct"])) / 100))
            q = int(min(eq * D(str(self.c["risk_pct"])) / 100 / (px - stop), eq * D(str(self.c["max_position_pct"])) / 100 / px))
            if q < 1:
                continue
            tgt = r2(px * (1 + D(str(self.c["target_pct"])) / 100)) if self.c["target_pct"] else None
            self.db.add(PaperOrder(account_id=self.acc.id, symbol=x, side="BUY", kind="MARKET", qty=q, stop=stop, target=tgt, trail_pct=D(str(self.c["trail_pct"])) or None, placed=d,
                                   reason=f"{name}: {d} ke close par entry signal{(' (' + ', '.join(f'{k}={v:g}' for k, v in (s.get('params') or {}).items() if isinstance(v, (int, float))) + ')') if s.get('params') else ''}. Close ₹{px}, stop ₹{stop}."))


def advance(db, acc: PaperAccount, upto: date | None = None) -> int:
    ld = store.last_date(db)
    if not ld:
        return 0
    upto = min(upto or ld, ld)
    cal = [t.date() for t in store.index_history(db).index]
    since = acc.last_date
    todo = [d for d in cal if d <= upto and (d > since if since else d >= acc.started)]
    e = Engine(db, acc)
    for d in todo:
        e.step(d)
    db.commit()
    return len(todo)


def performance(db, acc) -> dict:
    eq = list(db.scalars(select(PaperEquity).where(PaperEquity.account_id == acc.id).order_by(PaperEquity.date)))
    fills = list(db.scalars(select(PaperOrder).where(PaperOrder.account_id == acc.id, PaperOrder.status == "filled")))
    tr = [dict(net=float(o.pnl), ret=0, exit=str(o.filled)) for o in fills if o.pnl is not None]
    out = dict(costs=float(sum((o.charges or 0 for o in fills), D(0))), slippage=float(sum((o.slippage or 0 for o in fills), D(0))))
    if len(eq) > 1:
        s = pd.Series([float(e.equity) for e in eq], pd.DatetimeIndex([e.date for e in eq]))
        b = store.index_history(db).close.reindex(s.index).ffill()
        out |= B.stats(s, tr, float(acc.capital), out["costs"], b)
        out["day_pnl"] = round(float(s.iloc[-1] - s.iloc[-2]), 2)
        out["curve"] = [dict(d=str(d.date()), v=round(v, 2), b=round(float(q / b.iloc[0] * float(acc.capital)), 2)) for d, v, q in zip(s.index, s, b)]
    return out
