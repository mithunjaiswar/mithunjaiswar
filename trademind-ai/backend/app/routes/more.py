"""F&O tracking, IPO documents, fund overlap and push devices."""
from collections import defaultdict
from datetime import date
from decimal import Decimal as D
from itertools import combinations
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import importers, jobs, push, service
from ..config import SCHEDULER
from ..engines import fo as FO
from ..engines.charges import r2
from ..market import extra, store
from ..market.calendar import now_ist
from ..models import FoPrice, FoTrade, Fundamental, FundPortfolio, Instrument, MFHolding, PushSub
from ..security import Ctx, audit, current, throttle

r = APIRouter(prefix="/api")
Me = Annotated[Ctx, Depends(current)]
Z = D(0)


def fetch_fo_prices():
    """After new contracts arrive: in the background when the scheduler runs, inline otherwise."""
    if SCHEDULER:
        jobs.spawn("fo")
    else:
        try:
            extra.fo_update()
        except Exception:  # noqa: BLE001 - prices stay unknown and are shown as such
            pass


# ---------- futures & options ----------
@r.get("/fo")
def fo_view(c: Me):
    ts = c.all(FoTrade)
    ps = defaultdict(list)
    for p in c.db.scalars(select(FoPrice).where(FoPrice.contract.in_({t.contract for t in ts})).order_by(FoPrice.date)):
        ps[p.contract].append(p)
    out = FO.build(ts, ps, now_ist().date(), c.setting("charge_rates") or None)
    ban = store.kv_get(c.db, "fo_ban", {}) or {}
    for x in out["open"]:
        x["banned"] = x["underlying"] in ban.get("symbols", [])
    if any(x["how"] == "expiry" and x["opt"] and x["close"] > 0 and x["underlying"] not in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SENSEX", "BANKEX") for x in out["closed"]):
        out["warnings"].append("Stock options ITM expire hone par shares ki delivery hoti hai. Wo shares equity tradebook mein alag se aate hain; dono ka P&L jodte waqt dhyan rakhein.")
    return out | dict(ban=ban, trades=len(ts), note="F&O ka hisaab equity portfolio, net worth aur returns mein NAHI joda jata. Expiry par settlement exchange ki final settlement price se hota hai. Ye sirf tracking hai, trade ki salah nahi.")


@r.get("/fo/trades")
def fo_trades(c: Me, page: int = Query(0, ge=0)):
    q = c.q(FoTrade)
    tot = c.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = c.db.scalars(q.order_by(FoTrade.date.desc(), FoTrade.time.desc(), FoTrade.id.desc()).offset(page * 100).limit(100))
    return dict(total=tot, rows=[{k: getattr(t, k) for k in ("id", "contract", "exchange", "side", "qty", "price", "date", "time", "charges", "source")} for t in rows])


class FoIn(BaseModel):
    contract: str = Field(min_length=5, max_length=60)
    exchange: Literal["NSE", "BSE"] = "NSE"
    side: Literal["BUY", "SELL"]
    qty: Annotated[D, Field(gt=0, le=D("1e9"), max_digits=20, decimal_places=0)]
    price: Annotated[D, Field(gt=0, le=D("1e9"), max_digits=20, decimal_places=4)]
    date: date


@r.post("/fo/trades")
def fo_add(b: FoIn, c: Me):
    if b.date > now_ist().date():
        raise HTTPException(422, "Date future mein nahi ho sakti")
    k = importers.FoResolver()(b.contract, b.date, b.exchange)
    if not k:
        raise HTTPException(422, "Ye contract us din ki exchange file mein nahi mila. Naam broker jaisa likhein, jaise NIFTY27JAN25000CE.")
    n = c.db.scalar(select(func.count()).select_from(c.q(FoTrade).where(FoTrade.source == "manual").subquery()))
    row = c.add(FoTrade, **k, exchange=b.exchange, side=b.side, qty=b.qty, price=b.price, date=b.date, source="manual", dedupe=importers.h("manual", n, now_ist().isoformat(), k["contract"]))
    fetch_fo_prices()
    return dict(id=row.id, contract=k["contract"])


@r.delete("/fo/trades/{rid}")
def fo_del(rid: int, c: Me):
    c.db.delete(c.one(FoTrade, rid))
    c.db.commit()
    return dict(ok=True)


# ---------- IPO documents ----------
@r.get("/ipo/documents")
def offers(c: Me):
    o = store.kv_get(c.db, "offers", {}) or {}
    listed = {importers.norm(n).replace(" limited", "") for n in c.db.scalars(select(Instrument.name))}
    rows = [x | dict(listed=importers.norm(x["company"]).replace(" limited", "") in listed) for x in o.get("rows", [])]
    return dict(rows=rows, at=o.get("at"), note="Ye exchange/SEBI par file hue documents hain. Issue ki dates, price band aur lot size document ke andar hote hain; unhe yahan se khud padhein. GMP unofficial hota hai, isliye nahi dikhaya jata.")


# ---------- results coverage ----------
@r.get("/results/latest")
def results(c: Me):
    F = Fundamental
    q = select(F.symbol, F.period_end, F.field, F.value, F.source).where(F.source.startswith("NSE filing"), F.period == "Q", F.field.in_(["revenue", "net_income", "eps"])).order_by(F.period_end.desc()).limit(1200)
    out = {}
    for s, d, f, v, src in c.db.execute(q):
        out.setdefault((s, d), dict(symbol=s, period_end=d, source=src))[f] = v
    return dict(rows=list(out.values())[:200], companies=c.db.scalar(select(func.count(func.distinct(F.symbol))).where(F.source.startswith("NSE filing"))),
                note="NSE ka feed sirf sabse naye results deta hai. Isliye list dheere-dheere badhti hai, aur app band rahne par aaye results chhoot sakte hain.")


# ---------- mutual fund overlap ----------
@r.post("/mf/portfolio")
async def fund_upload(c: Me, file: UploadFile = File(...), sheet: str = Form(""), code: str = Form("")):
    """Without `sheet`: list what the workbook holds. With it: save that fund's portfolio."""
    throttle(f"mfp:{c.user.id}", 60, 600)
    try:
        got = importers.parse_fund_portfolio(await file.read(), file.filename or "")
    except importers.ImportProblem as e:
        raise HTTPException(422, str(e)) from e
    if not sheet:
        return dict(sheets=[dict(sheet=x["sheet"], fund=x["fund"], holdings=len(x["rows"]), total_pct=round(float(x["total_pct"]), 2)) for x in got])
    x = next((x for x in got if x["sheet"] == sheet), None)
    if not x:
        raise HTTPException(422, "Ye sheet file mein nahi mili")
    mine = c.db.scalar(c.q(MFHolding).where(MFHolding.code == code).limit(1)) if code else None
    if code and not mine:
        raise HTTPException(422, "Ye fund aapki holdings mein nahi hai")
    name = mine.name if mine else x["fund"]
    for o in c.db.scalars(c.q(FundPortfolio).where(FundPortfolio.fund == name[:200])):
        c.db.delete(o)
    c.db.flush()
    c.db.add_all([FundPortfolio(user_id=c.user.id, space=c.space, fund=name[:200], code=code or None, isin=y["isin"], name=y["name"], industry=y["industry"], pct=y["pct"]) for y in x["rows"]])
    c.db.commit()
    audit(c.db, "fund_portfolio", name[:80], c.user.id)
    return dict(fund=name, holdings=len(x["rows"]))


@r.delete("/mf/portfolio")
def fund_del(fund: str, c: Me):
    for o in c.db.scalars(c.q(FundPortfolio).where(FundPortfolio.fund == fund)):
        c.db.delete(o)
    c.db.commit()
    return dict(ok=True)


@r.get("/mf/overlap")
def overlap(c: Me):
    f = defaultdict(dict)
    code, at, nm, ind = {}, {}, {}, {}
    for x in c.all(FundPortfolio):
        f[x.fund][x.isin] = x.pct
        code[x.fund], at[x.fund], nm[x.isin], ind[x.isin] = x.code, x.created_at, x.name, x.industry
    pairs = []
    for a, b in combinations(sorted(f), 2):
        both = {i: min(f[a][i], f[b][i]) for i in f[a].keys() & f[b].keys()}
        pairs.append(dict(a=a, b=b, overlap=r2(sum(both.values(), Z)), common=len(both), top=[dict(name=nm[i], a=r2(f[a][i]), b=r2(f[b][i])) for i in sorted(both, key=both.get, reverse=True)[:8]]))
    val = {x["code"]: x["value"] for x in service.mf_view(c)["items"] if x["value"] is not None}
    ex, src, covered = defaultdict(lambda: Z), defaultdict(dict), Z
    for fund, hs in f.items():
        if v := val.get(code[fund]):
            covered += v
            for i, p in hs.items():
                ex[i] += v * p / 100
                src[i][fund] = r2(v * p / 100)
    sym = {i.symbol: (i.isin, i.name) for i in c.db.scalars(select(Instrument)) if i.isin}
    for h in service.portfolio(c)["holdings"] if ex else []:
        if h["value"] is not None and h["symbol"] in sym:
            i, n = sym[h["symbol"]]
            nm.setdefault(i, n)
            ex[i] += h["value"]
            src[i]["Direct shares"] = r2(h["value"])
    tot = sum(ex.values(), Z)
    return dict(funds=[dict(fund=k, code=code[k], holdings=len(v), total_pct=r2(sum(v.values(), Z)), uploaded=at[k], value=val.get(code[k])) for k, v in sorted(f.items())], pairs=sorted(pairs, key=lambda x: -x["overlap"]),
                exposure=[dict(name=nm[i], value=r2(v), pct=r2(v / tot * 100), sources=src[i]) for i, v in sorted(ex.items(), key=lambda x: -x[1])[:30]] if tot else [], covered=r2(covered),
                note="Overlap = dono funds mein common stocks ke chhote weight ka jod. Ye AMC ki us mahine ki file par aadharit hai jo aapne upload ki; fund uske baad badal chuka ho sakta hai.")


# ---------- push devices ----------
class Sub(BaseModel):
    endpoint: str = Field(max_length=1000)
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)
    device: str = Field("", max_length=120)


@r.get("/push")
def push_state(c: Me):
    return dict(key=push.public_key(), devices=[dict(id=s.id, device=s.device, added=s.created_at) for s in c.db.scalars(select(PushSub).where(PushSub.user_id == c.user.id).order_by(PushSub.id))])


@r.post("/push")
def push_add(b: Sub, c: Me):
    if not push.valid(b.endpoint, b.p256dh, b.auth):
        raise HTTPException(422, "Is browser ka push service pehchana nahi gaya")
    n = c.db.scalar(select(func.count()).select_from(PushSub).where(PushSub.user_id == c.user.id))
    if x := c.db.scalar(select(PushSub).where(PushSub.endpoint == b.endpoint)):
        x.user_id, x.p256dh, x.auth, x.device = c.user.id, b.p256dh, b.auth, b.device
    elif n >= 10:
        raise HTTPException(409, "10 devices se zyada nahi. Purana device hatayein.")
    else:
        c.db.add(PushSub(user_id=c.user.id, **b.model_dump()))
    c.db.commit()
    audit(c.db, "push_on", b.device, c.user.id)
    return dict(ok=True)


@r.delete("/push/{sid}")
def push_del(sid: int, c: Me):
    x = c.db.get(PushSub, sid)
    if not x or x.user_id != c.user.id:
        raise HTTPException(404, "Device nahi mila")
    c.db.delete(x)
    c.db.commit()
    return dict(ok=True)
