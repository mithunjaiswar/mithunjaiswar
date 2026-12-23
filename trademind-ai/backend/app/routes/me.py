"""Everything that belongs to the owner: portfolio, imports, brokers, risk, journal, money, alerts, reports, settings."""
import csv
import io
from datetime import date, datetime
from decimal import Decimal as D
from typing import Annotated, Literal

import pandas as pd
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import backup, brokers, demo, importers, jobs, reports, service
from ..db import utcnow
from ..engines import alerts, assistant
from ..engines import finance as FN
from ..engines import journal as J
from ..market import amfi, live, store
from ..market.calendar import now_ist
from ..models import SCOPED, Alert, BrokerConn, BrokerHolding, CashFlow, FinanceItem, FinanceTxn, FoTrade, Goal, Instrument, IpoEntry, JobRun, Journal, MFHolding, MFNav, Notification, PaperAccount, Report, Trade, Watch
from .more import fetch_fo_prices
from ..security import Ctx, audit, current, decrypt, encrypt, throttle

r = APIRouter(prefix="/api")
Me = Annotated[Ctx, Depends(current)]
Pos = Annotated[D, Field(gt=0, le=D("1e12"), max_digits=20, decimal_places=6)]
NN = Annotated[D, Field(ge=0, le=D("1e12"), max_digits=20, decimal_places=6)]
Txt = lambda n: Annotated[str, Field(min_length=1, max_length=n)]  # noqa: E731


def bad(e):
    return HTTPException(422, str(e))


def sym(db, s):
    s = importers.clean_symbol(s)
    if not db.get(Instrument, s):
        raise HTTPException(422, f"{s} NSE list mein nahi mila")
    return s


# ---------- generic create / update / delete ----------
def crud(path, model, schema, prep=None):
    @r.post(path, name=f"create {path}")
    def create(b: schema, c: Me):
        d = b.model_dump()
        return dict(id=c.add(model, **(prep(c, d) if prep else d)).id)

    @r.put(path + "/{rid}", name=f"update {path}")
    def update(rid: int, b: schema, c: Me):
        row, d = c.one(model, rid), b.model_dump()
        for k, v in (prep(c, d, row) if prep else d).items():
            setattr(row, k, v)
        c.db.commit()
        return dict(id=rid)

    @r.delete(path + "/{rid}", name=f"delete {path}")
    def delete(rid: int, c: Me):
        c.db.delete(c.one(model, rid))
        c.db.commit()
        return dict(ok=True)


class TradeIn(BaseModel):
    symbol: Txt(40)
    side: Literal["BUY", "SELL"]
    qty: Pos
    price: Pos
    date: date
    time: str | None = Field(None, pattern=r"^\d\d:\d\d(:\d\d)?$")
    exchange: Literal["NSE", "BSE"] = "NSE"
    charges: NN | None = None
    strategy: str | None = Field(None, max_length=60)


def prep_trade(c, d, row=None):
    if d["date"] > now_ist().date():
        raise HTTPException(422, "Date future mein nahi ho sakti")
    d["symbol"], d["strategy"] = sym(c.db, d["symbol"]), (d["strategy"] or "").strip() or None
    if row is None:
        d |= dict(source="manual", dedupe=importers.h("manual", utcnow().isoformat(), d["symbol"]))
    return d


class Flow(BaseModel):
    date: date
    kind: Literal["deposit", "withdrawal", "dividend", "charge"]
    amount: Pos
    note: str = Field("", max_length=200)


class MF(BaseModel):
    code: Txt(12)
    units: Pos
    invested: NN
    folio: str = Field("", max_length=40)


def prep_mf(c, d, row=None):
    n = c.db.get(MFNav, d["code"])
    if not n:
        raise HTTPException(422, "Scheme AMFI list mein nahi mili")
    return d | dict(name=n.name)


class Item(BaseModel):
    kind: Literal["asset", "liability"]
    category: Txt(30)
    name: Txt(120)
    amount: NN
    emi: NN | None = None
    rate: Annotated[D, Field(ge=0, le=100)] | None = None


class Txn(BaseModel):
    date: date
    kind: Literal["income", "expense", "transfer"]
    category: Txt(40)
    amount: Pos
    note: str = Field("", max_length=300)
    essential: bool = False


class GoalIn(BaseModel):
    name: Txt(120)
    target: Pos
    saved: NN
    target_date: date


class Ipo(BaseModel):
    name: Txt(160)
    symbol: str | None = Field(None, max_length=40)
    issue_price: Pos
    qty_applied: int = Field(gt=0, le=10**7)
    qty_allotted: int | None = Field(None, ge=0, le=10**7)
    status: Literal["applied", "allotted", "not allotted", "listed", "sold"] = "applied"
    applied_on: date


class Jr(BaseModel):
    date: date
    symbol: str | None = Field(None, max_length=40)
    title: Txt(200)
    notes: str = Field("", max_length=8000)
    emotion: str | None = Field(None, max_length=40)
    planned_stop: Pos | None = None
    planned_target: Pos | None = None
    trade_id: int | None = None


def prep_jr(c, d, row=None):
    d["symbol"] = sym(c.db, d["symbol"]) if d["symbol"] else None
    if d["trade_id"]:
        c.one(Trade, d["trade_id"])
    return d


class AlertIn(BaseModel):
    kind: str
    symbol: str | None = None
    threshold: float | None = Field(None, gt=0, le=1e9)
    active: bool = True


def prep_alert(c, d, row=None):
    k = alerts.KINDS.get(d["kind"])
    if not k:
        raise HTTPException(422, "Alert type sahi nahi")
    d["symbol"] = sym(c.db, d["symbol"] or "") if k[1] else None
    if k[2] and d["threshold"] is None:
        raise HTTPException(422, "Threshold chahiye")
    return d | dict(last_key="")


crud("/trades", Trade, TradeIn, prep_trade)
crud("/cashflows", CashFlow, Flow)


@r.get("/cashflows")
def cashflows(c: Me):
    return c.all(CashFlow, CashFlow.date.desc(), CashFlow.id.desc())


crud("/mf", MFHolding, MF, prep_mf)
crud("/finance/items", FinanceItem, Item, lambda c, d, row=None: d | dict(as_of=now_ist().date()))
crud("/finance/txns", FinanceTxn, Txn, lambda c, d, row=None: d if row else d | dict(dedupe=importers.h("manual", utcnow().isoformat())))
crud("/goals", Goal, GoalIn)
crud("/ipo", IpoEntry, Ipo)
crud("/journal", Journal, Jr, prep_jr)
crud("/alerts", Alert, AlertIn, prep_alert)


# ---------- portfolio ----------
@r.get("/portfolio")
def portfolio(c: Me):
    p = service.portfolio(c)
    eq, ser, monthly = p.pop("eq"), [], []
    p.pop("book"), p.pop("trades")
    if len(eq):
        b = store.index_history(c.db).close.reindex(eq.index).ffill().bfill()
        f = lambda x: round(float(x), 2)  # noqa: E731
        cs = eq["cash"] if p["mode"] == "cash" else [None] * len(eq)
        ser = [dict(d=str(d.date()), value=f(v), equity=f(e), pnl=f(n), dd=f(x), idx=f(i), nifty=f(q / b.iloc[0] * 100), dep=f(dp), wd=f(w), cash=None if k is None else f(k), buy=f(by), sell=f(sl))
               for d, v, e, n, x, i, q, dp, w, k, by, sl in zip(eq.index, eq.holdings, eq.equity, eq.pnl, eq.drawdown, eq["index"], b, eq.dep, eq.wd, cs, eq.buy, eq.sell)]
        g = eq.groupby(eq.index.to_period("M"))
        monthly = [dict(m=str(k), pnl=f(x.pnl.sum()), ret=f(((1 + x.ret).prod() - 1) * 100), dep=f(x.dep.sum()), wd=f(x.wd.sum())) for k, x in g]
    hs = [h["symbol"] for h in p["holdings"]]
    flows = [dict(id=x.id, date=x.date, kind=x.kind, amount=x.amount, note=x.note) for x in c.all(CashFlow, CashFlow.date.desc())]
    return p | dict(series=ser, monthly=monthly, upcoming=service.upcoming(c, hs), flows=flows, feed=live.feed_status(c.db, c.user.id))


@r.get("/trades")
def trades(c: Me, symbol: str = "", page: int = Query(0, ge=0)):
    q = c.q(Trade)
    if symbol:
        q = q.where(Trade.symbol.contains(symbol.upper(), autoescape=True))
    al = list(c.db.scalars(q.order_by(Trade.date.desc(), Trade.time.desc(), Trade.id.desc())))
    cols = ("id", "symbol", "exchange", "side", "qty", "price", "date", "time", "charges", "strategy", "source")
    return dict(total=len(al), rows=[{k: getattr(t, k) for k in cols} for t in al[page * 100:page * 100 + 100]])


@r.get("/dividends")
def dividends(c: Me):
    p = service.portfolio(c)
    d = p["dividends"]
    y = {}
    for x in d:
        k = f"FY{(x['ex_date'].year + (x['ex_date'].month >= 4)) % 100:02d}"
        y[k] = y.get(k, D(0)) + x["amount"]
    tr = sum((x["amount"] for x in d if (now_ist().date() - x["ex_date"]).days < 365), D(0))
    cost = p["totals"]["invested"]
    return dict(rows=d[::-1], by_year=[dict(fy=k, amount=v) for k, v in y.items()], trailing=tr, yield_on_cost=round(float(tr / cost * 100), 2) if cost and d else None, source=p["source"],
                upcoming=[u for u in service.upcoming(c, [h["symbol"] for h in p["holdings"]], 90) if u["kind"] == "dividend"], note="Announced amount × ex-date se pehle ki quantity, TDS se pehle. Bank mein asli credit alag ho sakta hai.")


# ---------- imports ----------
@r.post("/import/{kind}")
async def import_file(kind: Literal["tradebook", "holdings", "bank", "mutualfund"], c: Me, file: UploadFile = File(...), commit: bool = Form(False), password: str = Form("", max_length=100)):
    raw, fos = await file.read(), []
    try:
        rows = await run_in_threadpool(importers.read_table, raw, file.filename or "", password, kind)
        if kind == "tradebook":
            out, errs, fos = await run_in_threadpool(importers.parse_tradebook, rows, importers.Resolver(c.db), "contract note" if raw[:4] == b"%PDF" else "import", importers.FoResolver())
        elif kind == "holdings":
            out, errs = importers.parse_holdings(rows, importers.Resolver(c.db))
        elif kind == "bank":
            out, errs = importers.parse_bank(rows)
        else:
            idx = {importers.norm(n.name): n for n in c.db.scalars(select(MFNav))}
            by_isin = {i: n for n in idx.values() for i in str(getattr(n, "isin", "") or "").split(",") if i}
            out, errs = importers.parse_mf(rows, lambda s, i: by_isin.get(i) or idx.get(importers.norm(s)))
    except importers.ImportProblem as e:
        raise bad(e) from e
    dup, unk = 0, []
    if kind in ("tradebook", "bank"):
        m = Trade if kind == "tradebook" else FinanceTxn
        have = set(c.db.scalars(select(m.dedupe).where(m.user_id == c.user.id, m.space == c.space)))
        new = [x for x in out if x["dedupe"] not in have]
        dup = len(out) - len(new)
    else:
        m, new = (BrokerHolding if kind == "holdings" else MFHolding), out
    fo_all = len(fos)
    if fos:
        have = set(c.db.scalars(select(FoTrade.dedupe).where(FoTrade.user_id == c.user.id, FoTrade.space == c.space)))
        fos = [x for x in fos if x["dedupe"] not in have]
        dup += fo_all - len(fos)
    if kind in ("tradebook", "holdings"):
        known = set(c.db.scalars(select(Instrument.symbol)))
        unk = sorted({x["symbol"] for x in out} - known)
    if commit:
        if kind == "holdings":           # a holdings file is a full statement: it replaces the previous import
            for o in c.db.scalars(c.q(BrokerHolding).where(BrokerHolding.source == "import")):
                c.db.delete(o)
            c.db.flush()
        if kind == "mutualfund":
            old = {(o.code, o.folio): o for o in c.all(MFHolding)}
            for x in list(new):
                if o := old.get((x["code"], x["folio"])):
                    o.units, o.invested = x["units"], x["invested"]
                    new.remove(x)
                    dup += 1
        c.db.add_all([m(user_id=c.user.id, space=c.space, **x) for x in new] + [FoTrade(user_id=c.user.id, space=c.space, **x) for x in fos])
        c.db.commit()
        if fos:
            await run_in_threadpool(fetch_fo_prices)
        audit(c.db, "import", f"{kind}: {len(new) + len(fos)} new, {dup} existing", c.user.id)
    show = [{k: v for k, v in x.items() if k != "dedupe"} for x in new[:50]] + [dict(symbol=x["contract"], exchange=x["exchange"], side=x["side"], qty=x["qty"], price=x["price"], date=x["date"], time=x["time"], source=x["source"], expiry=x["expiry"]) for x in fos[:50]]
    return dict(kind=kind, committed=commit, parsed=len(out) + fo_all, new=len(new) + len(fos), fo_new=len(fos), pdf=raw[:4] == b"%PDF", existing=dup, errors=errs[:50], error_count=len(errs), unknown_symbols=unk[:30], preview=show)


# ---------- brokers ----------
@r.get("/brokers")
def broker_list(c: Me):
    con = {b.broker: b for b in c.all(BrokerConn)}
    return dict(callback=brokers.CB, unsupported=brokers.UNSUPPORTED, brokers=[dict(key=k, **v, saved=k in con, status=con[k].status if k in con else None, last_sync=con[k].last_sync if k in con else None, message=con[k].message if k in con else "",
                quotes_on=bool(decrypt(con[k].secret).get("quotes")) if k in con else False) for k, v in brokers.BROKERS.items()])


def conn(c, b):
    x = c.db.scalar(c.q(BrokerConn).where(BrokerConn.broker == b))
    if not x:
        raise HTTPException(404, "Pehle broker credentials save karein")
    return x


@r.put("/brokers/{b}")
def broker_save(b: str, c: Me, body: dict = Body(...)):
    if b not in brokers.BROKERS:
        raise HTTPException(404, "Broker support nahi hai")
    if c.space == "demo":
        raise HTTPException(409, "Demo mode mein broker connect nahi hota. Pehle Real mode par jaayein.")
    x, need = c.db.scalar(c.q(BrokerConn).where(BrokerConn.broker == b)), brokers.BROKERS[b]["fields"]
    cur = decrypt(x.secret) if x else {}
    cur |= {k: str(body[k]).strip()[:4000] for k in need if body.get(k)}
    if "quotes" in body and brokers.BROKERS[b]["quotes"]:
        cur["quotes"] = bool(body["quotes"])
    if any(not cur.get(k) for k in need):
        raise HTTPException(422, "Sab fields bharein: " + ", ".join(need))
    x = x or c.add(BrokerConn, broker=b, secret=encrypt(cur))
    x.secret = encrypt(cur)
    if body.get("access_token"):
        x.status, x.message = "saved", "Naya token save ho gaya. Ab Sync now dabayein."
    c.db.commit()
    audit(c.db, "broker_saved", b, c.user.id)
    return dict(ok=True)


@r.delete("/brokers/{b}")
def broker_del(b: str, c: Me):
    c.db.delete(conn(c, b))
    c.db.commit()
    audit(c.db, "broker_removed", b, c.user.id)
    return dict(ok=True)


@r.get("/brokers/callback")
def broker_cb(state: str = "", request_token: str = "", code: str = "", auth_token: str = ""):
    """The broker redirects here cross-site, so the Strict cookie is absent. Hand over to the app, which finishes with auth.
    Values travel in the URL fragment: browsers never send that part to a server or put it in a Referer."""
    from urllib.parse import urlencode
    return RedirectResponse("/broker-finish#" + urlencode(dict(state=state, code=request_token or code or auth_token)), 302)


@r.get("/brokers/{b}/login")
def broker_login(b: str, c: Me):
    x = conn(c, b)
    try:
        return dict(url=brokers.login_url(b, decrypt(x.secret), encrypt(dict(s=c.session.id, b=b, t=utcnow().isoformat()))))
    except ValueError as e:
        raise bad(e) from e


@r.post("/brokers/finish")
def broker_finish(c: Me, body: dict = Body(...)):
    try:
        st = decrypt(str(body["state"]))
        fresh = (utcnow() - datetime.fromisoformat(st["t"])).total_seconds() < 900
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, "Login state sahi nahi. Dobara connect karein.") from e
    if st["s"] != c.session.id or not fresh or not body.get("code"):
        raise HTTPException(400, "Login state purana hai. Dobara connect karein.")
    x = conn(c, st["b"])
    try:
        x.secret, x.status, x.message = encrypt(brokers.exchange(st["b"], decrypt(x.secret), str(body["code"]))), "connected", "Login ho gaya"
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Broker ne login accept nahi kiya ({type(e).__name__}). API key/secret check karein.") from e
    c.db.commit()
    audit(c.db, "broker_login", st["b"], c.user.id)
    return dict(broker=st["b"])


@r.post("/brokers/{b}/sync")
def broker_sync(b: str, c: Me):
    x = conn(c, b)
    throttle(f"sync:{c.user.id}", 20, 600)
    if not decrypt(x.secret).get("access_token"):
        raise HTTPException(409, "Pehle broker login karein")
    try:
        out = brokers.sync(c.db, x)
    except PermissionError as e:
        raise HTTPException(409, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, "Broker se data nahi mila. Thodi der baad try karein.") from e
    c.set_setting(f"pos_{b}", reports.jsonable(dict(positions=out["positions"], funds=out["funds"], us=out.get("us"), at=utcnow().isoformat() + "Z")))
    return out


@r.get("/positions")
def positions(c: Me):
    """Broker day/F&O positions if synced, otherwise what the trades of the latest session imply."""
    syn = [dict(broker=v["name"], **s) for k, v in brokers.BROKERS.items() if (s := c.setting(f"pos_{k}"))]
    td = [t for t in c.all(Trade) if t.date == now_ist().date()]
    paper = []
    from ..engines.paper import Engine
    ld = store.last_date(c.db)
    for a in c.all(PaperAccount):
        e = Engine(c.db, a)
        for s, p in e.positions().items():
            lp = e.last_close(s, ld) or p.avg
            paper.append(dict(account=a.name, account_id=a.id, symbol=s, qty=p.qty, avg=round(p.avg, 2), ltp=lp, pnl=round((lp - p.avg) * p.qty, 2), stop=p.stop, target=p.target, opened=p.opened))
    return dict(broker=syn, today=[dict(symbol=t.symbol, side=t.side, qty=t.qty, price=t.price, time=t.time) for t in td], paper=paper)


# ---------- risk, journal ----------
@r.get("/risk")
def risk(c: Me):
    return service.risk_view(c)


class Size(BaseModel):
    capital: Pos
    entry: Pos
    stop: Pos
    max_loss: Pos
    target: Pos | None = None
    charges_pct: Annotated[D, Field(ge=0, le=5)] = D("0.25")
    slippage_pct: Annotated[D, Field(ge=0, le=5)] = D("0.1")
    max_position_pct: Annotated[D, Field(gt=0, le=100)] = D(100)


@r.post("/risk/position-size")
def psize(b: Size, c: Me):
    try:
        return FN.position_size(**b.model_dump())
    except ValueError as e:
        raise bad(e) from e


@r.get("/journal")
def journal(c: Me):
    p, js = service.portfolio(c), c.all(Journal, Journal.date.desc(), Journal.id.desc())
    a = J.analyse(p["trades"], p["trips"], js, p["totals"]["deposits"] or None)
    return dict(entries=js, analysis=a, weekly=J.weekly(p["trades"], p["trips"], now_ist().date(), js) if p["trips"] else None)


# ---------- money ----------
@r.get("/finance")
def finance(c: Me):
    f = service.finance(c)
    tx = c.all(FinanceTxn, FinanceTxn.date.desc(), FinanceTxn.id.desc())
    today, goals = now_ist().date(), []
    rate = c.setting("assumptions").get("goal_return", 8)
    for g in c.all(Goal, Goal.target_date):
        y = max((g.target_date - today).days / 365.25, 1 / 12)
        goals.append(dict(id=g.id, name=g.name, target=g.target, saved=g.saved, target_date=g.target_date, progress=round(float(min(g.saved / g.target, D(1)) * 100), 1), monthly_needed=FN.needed_sip(g.target, rate, y, g.saved)["monthly"], rate=rate))
    return f | dict(txns=[dict(id=t.id, date=t.date, kind=t.kind, category=t.category, amount=t.amount, note=t.note, essential=t.essential) for t in tx[:300]], txn_total=len(tx), goals=goals, profile=c.setting("profile"))


CALC = {"compound": FN.compound, "sip": FN.sip, "emi": FN.emi, "prepayment": FN.prepayment, "inflation": FN.inflation, "goal": FN.needed_sip, "retirement": FN.retirement, "emergency": FN.emergency, "projection": FN.projection}


@r.post("/calc/{name}")
def calc(name: str, c: Me, b: dict = Body(...)):
    if name not in CALC:
        raise HTTPException(404, "Calculator nahi mila")
    try:
        for k, v in b.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or abs(v) > 1e12 or k in ("years", "age", "retire_age", "life") and not 0 <= v <= 100 or "rate" in k and not 0 <= v <= 100 or k == "months" and not 0 <= v <= 600:
                raise ValueError(f"{k} ki value sahi nahi hai")
        return CALC[name](**b)
    except (ValueError, TypeError, ArithmeticError) as e:
        raise HTTPException(422, str(e) if isinstance(e, ValueError) else "Sab values sahi bharein") from e


@r.get("/mf")
def mf(c: Me):
    return service.mf_view(c)


@r.get("/mf/search")
def mf_search(q: str, c: Me):
    s = select(MFNav)
    for w in q.split()[:6]:
        s = s.where(MFNav.name.icontains(w, autoescape=True))
    return [dict(code=n.code, name=n.name, nav=n.nav, date=n.date, category=n.category) for n in c.db.scalars(s.order_by(MFNav.name).limit(40))] if len(q.strip()) > 2 else []


@r.get("/mf/nav/{code}")
def mf_nav(code: str, c: Me):
    if not code.isdigit() or not c.db.get(MFNav, code):
        raise HTTPException(404, "Scheme nahi mili")
    try:
        h = store.cached(("mf", code), lambda: amfi.nav_history(code))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, "NAV history provider (mfapi.in) abhi available nahi") from e
    s = pd.Series([x["nav"] for x in h], pd.to_datetime([x["date"] for x in h]))
    ret = {}
    for n, dd in (("1m", 30), ("6m", 182), ("1y", 365), ("3y", 1096), ("5y", 1826)):
        p = s[s.index <= s.index[-1] - pd.Timedelta(days=dd)]
        if len(p):
            k = s.iloc[-1] / p.iloc[-1]
            ret[n] = round(float((k ** (365.25 / dd) if dd > 366 else k) - 1) * 100, 2)
    return dict(history=h[-1300:], returns=ret, max_drawdown=round(float((s / s.cummax() - 1).min() * 100), 2), note="3y/5y annualised (CAGR) hain. Source: mfapi.in (AMFI NAV archive).")


@r.get("/ipo")
def ipo(c: Me):
    q = live.quotes(c.db, [i.symbol for i in c.all(IpoEntry) if i.symbol], c.user.id)
    out = []
    for i in c.all(IpoEntry, IpoEntry.applied_on.desc()):
        p = q.get(i.symbol or "", {}).get("price")
        out.append(dict(id=i.id, name=i.name, symbol=i.symbol, issue_price=i.issue_price, qty_applied=i.qty_applied, qty_allotted=i.qty_allotted, status=i.status, applied_on=i.applied_on, blocked=i.issue_price * i.qty_applied, price=p,
                        gain=round((D(str(p)) - i.issue_price) * i.qty_allotted, 2) if p and i.qty_allotted else None, gain_pct=round(float(D(str(p)) / i.issue_price - 1) * 100, 2) if p else None))
    return out


@r.get("/watchlist")
def watch(c: Me):
    w = c.all(Watch, Watch.symbol)
    from ..engines import scanner
    q, sn = live.quotes(c.db, [x.symbol for x in w], c.user.id), scanner.snapshots(c.db)
    return [dict(symbol=x.symbol, note=x.note, quote=q.get(x.symbol), **{k: sn.get(x.symbol, (0, {}))[1].get(k) for k in ("name", "tech_label", "risk", "spark", "m1", "y1", "rsi")}) for x in w]


@r.put("/watchlist/{s}")
def watch_add(s: str, c: Me):
    s = sym(c.db, s)
    if not c.db.scalar(c.q(Watch).where(Watch.symbol == s)):
        c.add(Watch, symbol=s)
    return dict(ok=True)


@r.delete("/watchlist/{s}")
def watch_del(s: str, c: Me):
    if x := c.db.scalar(c.q(Watch).where(Watch.symbol == s.upper())):
        c.db.delete(x)
        c.db.commit()
    return dict(ok=True)


# ---------- alerts ----------
@r.get("/alerts")
def alert_list(c: Me):
    import os
    return dict(rows=c.all(Alert, Alert.id.desc()), kinds=[dict(key=k, label=v[0], symbol=v[1], threshold=v[2], unit=v[3]) for k, v in alerts.KINDS.items()], channels=c.setting("channels"),
                ready=dict(email=bool(os.getenv("SMTP_HOST")), telegram=bool(os.getenv("TELEGRAM_BOT_TOKEN"))))


@r.post("/alerts/run/check")
def alert_check(c: Me):
    return dict(fired=alerts.evaluate(c))


@r.post("/alerts/run/test")
def alert_test(c: Me):
    throttle(f"test:{c.user.id}", 5, 600)
    return alerts.deliver(c.setting("channels"), "Test notification", "TradeMind AI se test message.", c) or dict(note="Koi external channel configured aur on nahi hai. In-app notifications chal rahe hain.")


@r.get("/notifications")
def notes(c: Me):
    n = list(c.db.scalars(c.q(Notification).order_by(Notification.id.desc()).limit(60)))
    return dict(unread=sum(not x.read for x in n), rows=[dict(id=x.id, title=x.title, body=x.body, level=x.level, link=x.link, read=x.read, at=x.created_at) for x in n])


@r.post("/notifications/read")
def notes_read(c: Me):
    for x in c.db.scalars(c.q(Notification).where(Notification.read.is_(False))):
        x.read = True
    c.db.commit()
    return dict(ok=True)


# ---------- assistant ----------
class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    context: str | None = Field(None, max_length=40)


@r.post("/assistant")
def ask(b: Ask, c: Me):
    if not store.last_date(c.db):
        return assistant.pack("empty", ["Market data abhi download ho raha hai. Pehla data aate hi jawab de paunga."])
    a = assistant.answer(c, b.text, b.context)
    if assistant.llm_ready(c) and a["intent"] not in ("guarantee", "help"):
        throttle(f"llm:{c.user.id}", 60, 3600)
        a = assistant.polish(b.text, a)
    return a


# ---------- reports, export ----------
@r.get("/reports")
def report_list(c: Me):
    return [dict(id=x.id, kind=x.kind, date=x.date) for x in c.db.scalars(c.q(Report).order_by(Report.date.desc(), Report.id.desc()).limit(120))]


@r.get("/reports/{rid}")
def report_get(rid: int, c: Me):
    x = c.one(Report, rid)
    return dict(id=x.id, kind=x.kind, date=x.date, data=x.data)


@r.post("/reports/{kind}")
def report_build(kind: Literal["premarket", "close", "weekly"], c: Me):
    if not store.last_date(c.db):
        raise HTTPException(409, "Pehle market data download hone dein")
    return reports.build(c, kind)


@r.get("/export/{what}.csv")
def export(what: Literal["trades", "pnl", "holdings", "transactions", "daily"], c: Me):
    if what == "transactions":
        rows = [dict(date=t.date, kind=t.kind, category=t.category, amount=t.amount, note=t.note) for t in c.all(FinanceTxn, FinanceTxn.date)]
    elif what == "trades":
        rows = [{"symbol": t.symbol, "isin": t.isin, "exchange": t.exchange, "trade_type": t.side.lower(), "quantity": t.qty, "price": t.price, "trade_date": t.date, "time": t.time, "charges": t.charges, "strategy": t.strategy} for t in c.all(Trade, Trade.date)]
    else:
        p = service.portfolio(c)
        if what == "holdings":
            rows = [{k: h[k] for k in ("symbol", "name", "sector", "qty", "avg", "invested", "price", "value", "pnl", "pnl_pct", "weight", "as_of")} for h in p["holdings"]]
        elif what == "pnl":
            rows = [{k: round(t[k], 2) if isinstance(t[k], D) else t[k] for k in ("symbol", "kind", "qty", "buy_date", "sell_date", "buy", "sell", "gross", "charges", "net", "days", "strategy")} for t in p["trips"]]
        else:
            rows = [dict(date=d.date(), holdings=round(x.holdings, 2), pnl=round(x.pnl, 2), drawdown=round(x.drawdown, 2)) for d, x in p["eq"].iterrows()]
    f = io.StringIO()
    if rows:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" and v else v  # noqa: E731 - spreadsheets run such cells as formulas
        w.writerows([{k: safe(v) for k, v in x.items()} for x in rows])
    return Response("\ufeff" + f.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="trademind-{c.space}-{what}.csv"'})


# ---------- settings, jobs, backup ----------
KEYS = {"providers", "assistant", "channels", "profile", "charge_rates", "dashboard", "prefs", "assumptions"}


@r.get("/settings")
def settings(c: Me):
    import os

    from ..engines.charges import DEFAULT, SOURCE
    out = {k: c.setting(k) for k in KEYS}
    out["providers"] = Ctx(c.db, c.user, c.session, "real").setting("providers")
    return dict(values=out, charge_defaults=DEFAULT, charge_source=SOURCE, claude_key=bool(os.getenv("ANTHROPIC_API_KEY")), smtp=bool(os.getenv("SMTP_HOST")), telegram=bool(os.getenv("TELEGRAM_BOT_TOKEN")), space=c.space)


@r.put("/settings/{key}")
def set_setting(key: str, c: Me, b: dict = Body(...)):
    if key not in KEYS or len(str(b)) > 20000:
        raise HTTPException(422, "Setting sahi nahi")
    if key == "charge_rates":
        from ..engines.charges import DEFAULT
        try:
            b = {k: str(D(str(v))) for k, v in b.items() if k in DEFAULT and 0 <= D(str(v)) <= 1000}
        except ArithmeticError as e:
            raise HTTPException(422, "Rates number hone chahiye") from e
    if key == "assumptions" and not 0 <= float(b.get("goal_return", 8)) <= 30:
        raise HTTPException(422, "Return assumption 0–30% ke beech rakhein")
    (Ctx(c.db, c.user, c.session, "real") if key == "providers" else c).set_setting(key, b)
    audit(c.db, "setting", key, c.user.id)
    return dict(ok=True)


@r.get("/health")
def health(c: Me):
    last = {}
    for j in c.db.scalars(select(JobRun).order_by(JobRun.id.desc()).limit(300)):
        last.setdefault(j.name, []).append(dict(status=j.status, started=j.started, finished=j.finished, detail=j.detail))
    return dict(feed=live.feed_status(c.db, c.user.id), quote_health=live.health, jobs=[dict(name=n, running=jobs.is_running(n), progress=jobs.progress.get(n), last=last.get(n, [])[:5], next=next((x.next_run_time.isoformat() for x in sorted([x for x in jobs.sched.get_jobs() if x.args[0] == n and x.next_run_time], key=lambda x: x.next_run_time)), None) if jobs.sched.running else None) for n in jobs.JOBS],
                scheduler=jobs.sched.running, news=store.kv_get(c.db, "news_health", {}), database=c.db.get_bind().dialect.name)


@r.post("/jobs/{name}")
def job_run(name: str, c: Me, days: int | None = Query(None, ge=5, le=1830)):
    if name not in jobs.JOBS:
        raise HTTPException(404, "Job nahi mila")
    if jobs.is_running(name):
        return dict(started=False, message="Ye kaam pehle se chal raha hai")
    jobs.spawn(name, *([days] if name == "eod" and days else []))
    return dict(started=True)


@r.post("/demo/seed")
def demo_seed(c: Me):
    if c.space != "demo":
        raise HTTPException(409, "Demo data sirf Demo mode mein banta hai")
    try:
        demo.seed(c)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return dict(ok=True)


@r.get("/demo/state")
def demo_state(c: Me):
    d = Ctx(c.db, c.user, c.session, "demo")
    return dict(seeded=c.db.scalar(d.q(Trade).limit(1)) is not None)


class Pass(BaseModel):
    passphrase: str = Field(min_length=10, max_length=200)


@r.post("/backup")
def backup_make(b: Pass, c: Me):
    audit(c.db, "backup", c.space, c.user.id)
    return Response(backup.dump(c, b.passphrase), media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="trademind-{c.space}-{now_ist():%Y%m%d}.tmbackup"'})


@r.post("/restore")
async def restore(c: Me, file: UploadFile = File(...), passphrase: str = Form(...)):
    throttle(f"restore:{c.user.id}", 10, 600)
    try:
        n = backup.load(c, await file.read(), passphrase)
    except ValueError as e:
        raise bad(e) from e
    audit(c.db, "restore", f"{c.space}: {n} rows", c.user.id)
    return dict(rows=n)


@r.post("/wipe")
def wipe(c: Me, b: dict = Body(...)):
    if b.get("confirm") != "DELETE":
        raise HTTPException(422, "Confirm karne ke liye DELETE likhein")
    for m in [*SCOPED, PaperAccount]:
        c.wipe(m)
    c.db.commit()
    audit(c.db, "wipe", c.space, c.user.id)
    return dict(ok=True)
