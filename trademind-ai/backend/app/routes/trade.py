"""Backtests and paper trading. Virtual money only."""
import threading
import traceback
from datetime import date
from decimal import Decimal as D
from typing import Literal

from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from ..db import SessionLocal
from ..engines import backtest as B
from ..engines import paper as P
from ..engines import strategies as S
from ..market import store
from ..models import BacktestRun, CorpAction, PaperAccount, PaperEquity, PaperOrder, PaperPosition, Strategy
from ..reports import jsonable
from .me import Me, Pos, bad, sym

r = APIRouter(prefix="/api")
state: dict[tuple, dict] = {}          # (user, space) -> progress of the running backtest
_lock = threading.Lock()               # one heavy computation at a time
RL = dict(capital=(1000, 1e10), max_positions=(1, 50), risk_pct=(.05, 10), stop_pct=(0, 50), trail_pct=(0, 50), slippage_pct=(0, 5), max_volume_pct=(.01, 10))


class Conf(BaseModel):
    name: str = Field("", max_length=80)
    key: str
    params: dict = {}
    symbols: list[str] | None = Field(None, max_length=50)
    size: int = Field(50, ge=5, le=200)
    start: date | None = None
    end: date | None = None
    risk: dict = {}

    def check(self, db):
        try:
            S.clean_params(self.key, self.params)
            if self.key == "custom":
                pn = store.panel(db)["close"].iloc[-300:, 0]
                import pandas as pd
                df = pd.DataFrame({k: pn for k in ("open", "high", "low", "close", "volume")}).ffill().bfill()
                S.signals("custom", df, self.params)
        except (ValueError, KeyError, TypeError) as e:
            raise bad(e if isinstance(e, ValueError) else "Rule adhura hai") from e
        for k, v in self.risk.items():
            if v is not None and (k not in RL or not isinstance(v, (int, float)) or not RL[k][0] <= v <= RL[k][1]):
                raise HTTPException(422, f"{k} ki value allowed range mein nahi")
        self.symbols = [sym(db, s) for s in self.symbols] if self.symbols else None
        return self


@r.get("/strategies/meta")
def meta(c: Me):
    pn = store.index_history(c.db).index
    return dict(templates=[dict(key=k, **{a: b for a, b in v.items() if a != "params"}, params=[dict(key=p, default=x[0], min=x[1], max=x[2], label=x[3]) for p, x in v["params"].items()]) for k, v in S.TEMPLATES.items()],
                unavailable=S.UNAVAILABLE, indicators=S.IND, ops=S.OPS, risk=B.RISK, first=str(pn[0].date()) if len(pn) else None, last=str(pn[-1].date()) if len(pn) else None)


@r.get("/strategies")
def saved(c: Me):
    return c.all(Strategy, Strategy.id.desc())


@r.post("/strategies")
def save(b: Conf, c: Me):
    b.check(c.db)
    return dict(id=c.add(Strategy, name=b.name or S.TEMPLATES[b.key]["name"], template=b.key, params=b.params, universe=dict(symbols=b.symbols, size=b.size), risk=b.risk).id)


@r.put("/strategies/{i}")
def resave(i: int, b: Conf, c: Me):
    b.check(c.db)
    x = c.one(Strategy, i)
    x.name, x.template, x.params, x.universe, x.risk = b.name or x.name, b.key, b.params, dict(symbols=b.symbols, size=b.size), b.risk
    c.db.commit()
    return dict(id=i)


@r.delete("/strategies/{i}")
def unsave(i: int, c: Me):
    c.db.delete(c.one(Strategy, i))
    c.db.commit()
    return dict(ok=True)


def _bt(uid, space, conf: Conf, me: dict):
    try:
        with _lock, SessionLocal() as db:
            div = [(a.symbol, a.ex_date, a.amount) for a in store.dividends(db, CorpAction.amount.is_not(None))] if conf.key == "dividend" else None
            res = B.full(store.panel(db), store.index_history(db).close, conf.key, conf.params, conf.risk, conf.symbols, conf.size, conf.start, conf.end, div, progress=lambda s: me.update(step=s))
            row = BacktestRun(user_id=uid, space=space, name=conf.name or res["name"], config=conf.model_dump(mode="json"), result=jsonable(res))
            db.add(row)
            db.commit()
            me.update(status="done", id=row.id)
    except ValueError as e:
        me.update(status="failed", error=str(e))
    except Exception:  # noqa: BLE001 - shown to the user, logged for repair
        traceback.print_exc()
        me.update(status="failed", error="Backtest mein andaruni error aaya. Period ya universe badal kar try karein.")


@r.post("/backtests")
def start(b: Conf, c: Me):
    if not store.last_date(c.db):
        raise HTTPException(409, "Pehle market data download hone dein")
    b.check(c.db)
    k = (c.user.id, c.space)
    if state.get(k, {}).get("status") == "running":
        raise HTTPException(409, "Ek backtest pehle se chal raha hai")
    state[k] = dict(status="running", step="Data")
    threading.Thread(target=_bt, args=(c.user.id, c.space, b, state[k]), daemon=True).start()
    return state[k]


@r.get("/backtests")
def runs(c: Me):
    rows = c.db.scalars(c.q(BacktestRun).order_by(BacktestRun.id.desc()).limit(40))
    return dict(current=state.get((c.user.id, c.space)), rows=[dict(id=x.id, name=x.name, at=x.created_at, key=x.config["key"], period=x.result["period"], stats=x.result["stats"], verdict=x.result["verdict"]["label"]) for x in rows])


@r.get("/backtests/{i}")
def run_get(i: int, c: Me):
    x = c.one(BacktestRun, i)
    return dict(id=x.id, name=x.name, at=x.created_at, config=x.config, result=x.result)


@r.delete("/backtests/{i}")
def run_del(i: int, c: Me):
    c.db.delete(c.one(BacktestRun, i))
    c.db.commit()
    return dict(ok=True)


# ---------- paper ----------
class Acc(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    capital: Pos = D(100000)
    strategy: Conf | None = None
    controls: dict = {}
    replay_from: date | None = None


def brief(db, a):
    perf = P.performance(db, a)
    return dict(id=a.id, name=a.name, capital=a.capital, cash=a.cash, strategy=a.strategy and dict(a.strategy, label=S.TEMPLATES[a.strategy["key"]]["name"]), controls=P.clean_controls(a.controls), state=a.state, started=a.started, last_date=a.last_date, replay=a.replay, active=a.active,
                equity=(a.state or {}).get("equity", a.capital), perf={k: v for k, v in perf.items() if k != "curve"}, spark=[x["v"] for x in perf.get("curve", [])[-60:]]), perf


@r.get("/paper")
def accounts(c: Me):
    return dict(accounts=[brief(c.db, a)[0] for a in c.all(PaperAccount, PaperAccount.id)], defaults=P.CONTROLS, limits=P.LIMITS, last=store.last_date(c.db),
                note="Virtual paisa. Fills official NSE daily data se simulate hote hain: order agle session ke open par, charges aur slippage ke saath. Broker ko koi order nahi jata.")


@r.post("/paper")
def create(b: Acc, c: Me):
    ld = store.last_date(c.db)
    if not ld:
        raise HTTPException(409, "Pehle market data download hone dein")
    if b.capital < 1000:
        raise HTTPException(422, "Virtual capital kam se kam ₹1,000 rakhein")
    if b.strategy:
        b.strategy.check(c.db)
    try:
        ctl = P.clean_controls(b.controls)
    except (ValueError, TypeError) as e:
        raise bad(e) from e
    st = b.replay_from or ld
    if st > ld:
        raise HTTPException(422, "Replay date future mein hai")
    if (ld - st).days > 800:
        raise HTTPException(422, "Replay zyada se zyada 800 din pehle se")
    if len(c.all(PaperAccount)) >= 10:
        raise HTTPException(409, "Zyada se zyada 10 paper accounts")
    s = b.strategy and dict(key=b.strategy.key, params=b.strategy.params, universe=dict(symbols=b.strategy.symbols, size=b.strategy.size))
    a = c.add(PaperAccount, name=b.name, capital=b.capital, cash=b.capital, strategy=s, controls=ctl, state={}, started=st, replay=b.replay_from is not None)
    P.advance(c.db, a)
    return dict(id=a.id)


@r.get("/paper/{i}")
def account(i: int, c: Me):
    a = c.one(PaperAccount, i)
    b, perf = brief(c.db, a)
    e, ld = P.Engine(c.db, a), store.last_date(c.db)
    pos = []
    for s, p in e.positions().items():
        lp = e.last_close(s, ld) or p.avg
        pos.append(dict(symbol=s, qty=p.qty, avg=round(p.avg, 2), price=lp, value=round(lp * p.qty, 2), pnl=round(lp * p.qty - p.cost, 2), pnl_pct=round(float(lp * p.qty / p.cost - 1) * 100, 2), stop=p.stop, target=p.target, trail_pct=p.trail_pct, opened=p.opened, reason=p.reason))
    od = c.db.scalars(select(PaperOrder).where(PaperOrder.account_id == i).order_by(PaperOrder.id.desc()).limit(300))
    return b | dict(curve=perf.get("curve", []), positions=pos, orders=[{k: getattr(o, k) for k in ("id", "symbol", "side", "kind", "qty", "limit_price", "stop", "target", "status", "reason", "reject", "placed", "filled", "fill_price", "charges", "slippage", "pnl")} for o in od], blocked=e.blocked(ld, a.state or {}), last=ld)


@r.put("/paper/{i}")
def update(i: int, c: Me, b: dict = Body(...)):
    a = c.one(PaperAccount, i)
    if "controls" in b:
        try:
            a.controls = P.clean_controls(b["controls"])
        except (ValueError, TypeError) as e:
            raise bad(e) from e
    if "active" in b:
        a.active = bool(b["active"])
    if b.get("clear_cooldown"):
        a.state = {k: v for k, v in (a.state or {}).items() if not k.startswith("cooldown")}
    c.db.commit()
    return dict(ok=True)


class Order(BaseModel):
    symbol: str
    side: Literal["BUY", "SELL"]
    kind: Literal["MARKET", "LIMIT", "SL"] = "MARKET"
    qty: int = Field(gt=0, le=10**7)
    limit_price: Pos | None = None
    stop: Pos | None = None
    target: Pos | None = None
    trail_pct: Pos | None = None
    reason: str = Field("", max_length=500)


@r.post("/paper/{i}/orders")
def order(i: int, b: Order, c: Me):
    a, s = c.one(PaperAccount, i), sym(c.db, b.symbol)
    if b.kind != "MARKET" and b.limit_price is None:
        raise HTTPException(422, "Limit/trigger price chahiye")
    e, ld = P.Engine(c.db, a), store.last_date(c.db)
    lp = e.last_close(s, ld)
    if not lp:
        raise HTTPException(422, "Is stock ka price data nahi hai")
    ref = b.limit_price or lp
    if b.side == "BUY":
        if b.stop and b.stop >= ref:
            raise HTTPException(422, "Stop-loss entry price se neeche hona chahiye")
        if b.target and b.target <= ref:
            raise HTTPException(422, "Target entry price se upar hona chahiye")
        if w := e.blocked(ld, a.state or {}):
            raise HTTPException(409, w)
    elif s not in e.positions():
        raise HTTPException(422, "Bechne ke liye position nahi hai (short selling off)")
    o = PaperOrder(account_id=i, symbol=s, side=b.side, kind=b.kind, qty=b.qty, limit_price=b.limit_price if b.kind != "MARKET" else None, stop=b.stop, target=b.target, trail_pct=b.trail_pct, reason=b.reason or "Manual paper order", placed=ld)
    c.db.add(o)
    c.db.commit()
    return dict(id=o.id, message=f"Order {ld} ke baad wale session ke data par fill hoga")


@r.delete("/paper/{i}/orders/{oid}")
def cancel(i: int, oid: int, c: Me):
    c.one(PaperAccount, i)
    o = c.db.get(PaperOrder, oid)
    if not o or o.account_id != i or o.status != "pending":
        raise HTTPException(404, "Pending order nahi mila")
    o.status = "cancelled"
    c.db.commit()
    return dict(ok=True)


@r.delete("/paper/{i}")
def remove(i: int, c: Me):
    a = c.one(PaperAccount, i)
    for m in (PaperOrder, PaperPosition, PaperEquity):
        c.db.execute(delete(m).where(m.account_id == i))
    c.db.delete(a)
    c.db.commit()
    return dict(ok=True)
