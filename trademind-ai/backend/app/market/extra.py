"""More official daily files: BSE index summary, F&O bhavcopy, offer documents and company results (XBRL).

Everything here is a file the exchange or regulator publishes. A file that is missing stays missing: nothing is estimated.
"""
import csv
import html
import io
import re
import time
import zipfile
from datetime import date, datetime, timedelta

import httpx
from defusedxml.ElementTree import fromstring
from sqlalchemy import func, select

from ..db import SessionLocal, upsert
from ..models import FoPrice, Fundamental, IndexPrice, Instrument
from . import nse, store
from .calendar import is_trading_day, now_ist

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (personal research; low volume)"}
BSE = "https://www.bseindia.com"


def _bse(path: str) -> bytes | None:
    r = httpx.get(BSE + path, headers=UA, timeout=40, follow_redirects=True)
    return r.content if r.status_code == 200 and b"," in r.content[:200] and b"<html" not in r.content[:500].lower() else None


# ---------- BSE indices ----------
BSE_INDICES = {"SENSEX": "SENSEX", "BANKEX": "BSE BANKEX", "BSE500": "BSE 500", "MIDCAP": "BSE MIDCAP", "SMLCAP": "BSE SMALLCAP"}
BSE_FROM = date(2025, 4, 9)         # the exchange's file archive does not go back further than this


def parse_bse_indices(raw: bytes, d: date) -> list[dict]:
    out = []
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace").lstrip("\ufeff"))):
        name, c = BSE_INDICES.get((r.get("IndexID") or "").strip()), nse.num(r.get("ClosePrice"))
        if name and c:
            out.append(dict(name=name, date=d, open=nse.num(r["OpenPrice"]), high=nse.num(r["HighPrice"]), low=nse.num(r["LowPrice"]), close=c, volume=None, turnover=None, pe=None, pb=None, div_yield=None))
    return out


def bse_update() -> str:
    """Fetch the sessions NSE traded on that the store does not have yet."""
    with SessionLocal() as db:
        have = set(db.scalars(select(IndexPrice.date).where(IndexPrice.name == "SENSEX")))
        days = [d for d in db.scalars(select(IndexPrice.date).where(IndexPrice.name == "NIFTY 50", IndexPrice.date >= BSE_FROM).order_by(IndexPrice.date.desc())) if d not in have]
        gone = set(store.kv_get(db, "bse_absent", []))
        n, bad = 0, 0
        for d in days:
            if str(d) in gone:
                continue
            try:
                raw = _bse(f"/bsedata/Index_Bhavcopy/INDEXSummary_{d:%d%m%Y}.csv")
            except httpx.HTTPError:
                bad += 1
                if bad > 5:
                    break
                continue
            if rows := parse_bse_indices(raw, d) if raw else []:
                upsert(db, IndexPrice, rows, ["name", "date"])
                n += 1
            elif (now_ist().date() - d).days > 7:
                gone.add(str(d))
            if n % 20 == 0:
                db.commit()
            time.sleep(.15)
        db.commit()
        store.kv_set(db, "bse_absent", sorted(gone))
    if n:
        store.clear_cache()
    if bad > 5 and not n:
        raise RuntimeError("BSE index file server jawab nahi de raha")
    return f"BSE indices: {n} sessions"


# ---------- futures & options ----------
_fo: dict[tuple, dict] = {}


def parse_fo(raw: bytes) -> dict[str, dict]:
    if raw[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(raw))
        raw = z.read(z.namelist()[0])
    out = {}
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace"))):
        c = nse.num(r["ClsPric"])
        out[r["FinInstrmNm"].strip().upper()] = dict(contract=r["FinInstrmNm"].strip().upper(), date=nse.pdate(r["TradDt"]) or date.fromisoformat(r["TradDt"]), underlying=r["TckrSymb"].strip(), expiry=date.fromisoformat(r["FininstrmActlXpryDt"]),
                                                     strike=nse.num(r["StrkPric"]) or None, opt=r["OptnTp"].strip() or None, close=c, settle=nse.num(r["SttlmPric"]), spot=nse.num(r["UndrlygPric"]), oi=nse.num(r["OpnIntrst"]), lot=int(nse.num(r["NewBrdLotQty"]) or 0) or None, token=r["FinInstrmId"])
    return out


def fo_file(d: date, exchange="NSE") -> dict[str, dict]:
    """Every contract of one session, or {} when the exchange has no file for that day."""
    k = (d, exchange)
    if k not in _fo:
        if exchange == "BSE":
            raw = _bse(f"/download/Bhavcopy/Derivative/BhavCopy_BSE_FO_0_0_0_{d:%Y%m%d}_F_0000.CSV")
        else:
            raw = nse.fetch(f"/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip", f"fo_{d:%Y%m%d}.zip")
        if not raw:
            return {}
        if len(_fo) > 5:
            _fo.pop(next(iter(_fo)))
        _fo[k] = parse_fo(raw)
    return _fo[k]


def fo_near(d: date, exchange="NSE", back=7) -> dict[str, dict]:
    """The file for `d`, or the closest earlier session when that one is not out yet."""
    for i in range(back):
        x = d - timedelta(days=i)
        if x.weekday() < 5 and (x.year < 2026 or is_trading_day(x)) and (f := fo_file(x, exchange)):
            return f
    return {}


def fo_update() -> str:
    """Prices for contracts people hold, plus the settlement row of contracts that expired."""
    from ..models import FoTrade
    with SessionLocal() as db:
        last = store.last_date(db)
        con = {}
        for t in db.scalars(select(FoTrade)):
            con[t.contract] = (t.expiry, t.exchange)
        have = set(db.execute(select(FoPrice.contract, FoPrice.date)).all())
        want: dict[tuple, set] = {}
        for c, (x, ex) in con.items():
            d = min(x, last) if last else None
            if d and (c, d) not in have:
                want.setdefault((d, ex), set()).add(c)
        n = 0
        for (d, ex), cs in sorted(want.items()):
            f = fo_file(d, ex)
            rows = [{k: v for k, v in f[c].items() if k != "token"} for c in cs if c in f]
            for r in rows:
                r["date"] = d
            upsert(db, FoPrice, rows, ["contract", "date"])
            n += len(rows)
        db.commit()
        try:
            if raw := nse.fetch("/content/fo/fo_secban.csv"):
                store.kv_set(db, "fo_ban", parse_ban(raw))
        except httpx.HTTPError:
            pass
    return f"F&O: {n} contract prices"


def parse_ban(raw: bytes) -> dict:
    t = raw.decode("utf-8", "replace").splitlines()
    m = re.search(r"(\d{2}-[A-Z]{3}-\d{4})", t[0].upper()) if t else None
    return dict(date=str(datetime.strptime(m[1].title(), "%d-%b-%Y").date()) if m else None, symbols=[x.split(",")[1].strip() for x in t[1:] if "," in x])


# ---------- IPO / offer documents ----------
DOC = {"DRHP": "Draft papers (DRHP)", "DP_DRHP": "Draft papers (DRHP)", "RHP": "Red herring prospectus (RHP)", "PROSP": "Final prospectus", "ADV": "Public advertisement"}


def parse_offers(raw: bytes) -> list[dict]:
    out = []
    for it in fromstring(raw.strip()).iter("item"):
        name, link, desc = ((it.findtext(k) or "").strip() for k in ("title", "link", "description"))
        m = re.search(r"has filled (\S+) for its IPO", desc)
        d = nse.pdate((it.findtext("pubDate") or "").strip()[:11])
        if name and m and d and link.startswith("https://"):
            out.append(dict(company=html.unescape(name), doc=DOC.get(m[1].upper(), m[1]), date=str(d), link=link, source="NSE offer documents"))
    return out


def parse_sebi_offers(raw: bytes) -> list[dict]:
    out = []
    for m in re.finditer(r"<td>\s*([A-Z][a-z]{2} \d{1,2}, \d{4})\s*</td>\s*<td>\s*<a href=[\"'](https://www\.sebi\.gov\.in/[^\"']+)[\"'][^>]*?title=\"([^\"<]+)", raw.decode("utf-8", "replace")):
        t = re.sub(r"\s+", " ", html.unescape(m[3])).strip()
        if re.search(r"rights|buy-?back|debenture|ncd", t, re.I):
            continue
        cut = re.search(r" - (?=(?:[A-Z]*RHP|addendum|corrigendum|prospectus|final|abridged|offer|draft|red)\b)", t, re.I)
        name, kind = (t[:cut.start()], t[cut.end():]) if cut else (t, "")
        k = kind.upper()
        out.append(dict(company=(name or t)[:160], doc=DOC["RHP"] if "RHP" in k and "DRHP" not in k else kind[:60] if "ADDENDUM" in k or "CORRIGENDUM" in k else DOC["DRHP"] if "DRHP" in k else kind[:60] or "Offer document",
                        date=str(datetime.strptime(m[1], "%b %d, %Y").date()), link=m[2], source="SEBI public issues"))
    return out


def offers_update() -> str:
    got, msg = [], []
    for nm, fn in (("NSE", lambda: parse_offers(nse.fetch("/content/RSS/Offer_Documents.xml") or b"<rss/>")),
                   ("SEBI", lambda: parse_sebi_offers(httpx.get("https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=15&smid=10", headers=UA, timeout=40, follow_redirects=True).raise_for_status().content))):
        try:
            x = fn()
            got += x
            msg.append(f"{nm}: {len(x)}")
        except Exception as e:  # noqa: BLE001 - one source down must not hide the other
            msg.append(f"{nm}: FAILED {type(e).__name__}")
    if not got:
        raise RuntimeError("; ".join(msg))
    with SessionLocal() as db:
        old = {x["link"]: x for x in (store.kv_get(db, "offers", {}) or {}).get("rows", [])}
        old |= {x["link"]: x for x in got}
        store.kv_set(db, "offers", dict(rows=sorted(old.values(), key=lambda x: x["date"], reverse=True)[:300], at=now_ist().isoformat()))
    return "Offer documents " + ", ".join(msg)


# ---------- company results ----------
FLOW = {"revenue": ["RevenueFromOperations"], "interest": ["FinanceCosts"], "pbt": ["ProfitBeforeExceptionalItemsAndTax", "ProfitBeforeExceptionalAndExtraordinaryItemsAndTax"],
        "dep": ["DepreciationDepletionAndAmortisationExpense", "DepreciationAndAmortisationExpense"], "net_all": ["ProfitLossForPeriod", "ProfitLossForThePeriod"], "net_own": ["ProfitOrLossAttributableToOwnersOfParent"],
        "eps": ["DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations"], "ocf": ["CashFlowsFromUsedInOperatingActivities"], "capex": ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"]}
STOCK = {"equity": ["EquityAttributableToOwnersOfParent", "ShareholdersFunds"], "total_assets": ["Assets"], "current_assets": ["CurrentAssets"], "current_liabilities": ["CurrentLiabilities"], "cash": ["CashAndCashEquivalents"],
         "b1": ["BorrowingsNoncurrent", "LongTermBorrowings"], "b2": ["BorrowingsCurrent", "ShortTermBorrowings"]}


def parse_results(raw: bytes) -> dict | None:
    """One filing -> {symbol, consolidated, rows}. Only whole quarters and whole years are used."""
    root = fromstring(raw)
    loc = lambda e: e.tag.rsplit("}", 1)[-1]  # noqa: E731
    ctx, sym = {}, None
    for c in root:
        if loc(c) != "context":
            continue
        p = {loc(x): (x.text or "").strip() for x in c.iter()}
        sym = sym or p.get("identifier")
        if not any(loc(x) in ("explicitMember", "typedMember") for x in c.iter()):
            ctx[c.get("id")] = (p.get("startDate"), p.get("endDate") or p.get("instant"))
    facts, meta = {}, {}
    for e in root:
        if (r := e.get("contextRef")) in ctx and e.text:
            facts.setdefault(r, {})[loc(e)] = e.text.strip()
            meta.setdefault(loc(e), e.text.strip())
    sym = meta.get("Symbol") or sym
    if not sym or meta.get("DescriptionOfPresentationCurrency", "INR") != "INR":
        return None
    pick = lambda f, ks: next((v for k in ks if (v := nse.num(f.get(k))) is not None), None)  # noqa: E731
    out = {}
    year_ends = {}
    for cid, (a, b) in ctx.items():
        f = facts.get(cid)
        if not f or not a or not b:
            continue
        n = (date.fromisoformat(b) - date.fromisoformat(a)).days + 1
        per = "Q" if 85 <= n <= 95 else "A" if 360 <= n <= 370 else None
        if not per:
            continue
        x = {k: pick(f, ks) for k, ks in FLOW.items()}
        if x["revenue"] is None and x["net_all"] is None:
            continue
        r = dict(revenue=x["revenue"], interest=x["interest"], eps=x["eps"], net_income=x["net_own"] or x["net_all"])
        if x["pbt"] is not None and x["interest"] is not None:
            r["ebit"] = x["pbt"] + x["interest"]
            if x["dep"] is not None:
                r["ebitda"] = r["ebit"] + x["dep"]
        if per == "A":
            year_ends[b] = 1
            r["ocf"] = x["ocf"]
            if x["capex"] is not None:
                r["capex"] = -abs(x["capex"])
                if x["ocf"] is not None:
                    r["fcf"] = x["ocf"] - abs(x["capex"])
        out[(per, b)] = r
    for cid, (a, b) in ctx.items():
        if a or not b or not (f := facts.get(cid)):
            continue
        x = {k: pick(f, ks) for k, ks in STOCK.items()}
        if x["total_assets"] is None:
            continue
        debt = x["b1"] + x["b2"] if x["b1"] is not None and x["b2"] is not None else None
        out.setdefault(("A" if b in year_ends else "Q", b), {}).update({k: x[k] for k in ("equity", "total_assets", "current_assets", "current_liabilities", "cash")} | {"total_debt": debt})
    cons = meta.get("NatureOfReportStandaloneConsolidated", "").lower().startswith("consol")
    src = f"NSE filing ({'consolidated' if cons else 'standalone'})"
    return dict(symbol=sym.upper(), consolidated=cons, rows=[dict(symbol=sym.upper(), period=p, period_end=date.fromisoformat(d), field=k, value=v, source=src) for (p, d), r in out.items() for k, v in r.items() if v is not None])


def store_results(db, res) -> int:
    """Consolidated wins over standalone; figures the user imported are never overwritten."""
    have = {(x.period, x.period_end, x.field): x.source for x in db.scalars(select(Fundamental).where(Fundamental.symbol == res["symbol"]))}
    cons_ends = {(p, d) for (p, d, _), s in have.items() if "consolidated" in s or s.startswith("Yahoo")}

    def ok(r):
        s = have.get((r["period"], r["period_end"], r["field"]))
        if res["consolidated"]:
            return s is None or s.startswith(("NSE filing", "Yahoo"))
        return (r["period"], r["period_end"]) not in cons_ends and (s is None or s.startswith("NSE filing"))
    rows = [r for r in res["rows"] if ok(r)]
    if res["consolidated"]:           # never leave one period half standalone, half consolidated
        for x in db.scalars(select(Fundamental).where(Fundamental.symbol == res["symbol"], Fundamental.source == "NSE filing (standalone)")):
            if (x.period, x.period_end) in {(r["period"], r["period_end"]) for r in rows}:
                db.delete(x)
        db.flush()
    upsert(db, Fundamental, rows, ["symbol", "period", "period_end", "field"])
    db.commit()
    return len(rows)


def results_update() -> str:
    raw = nse.fetch("/content/RSS/Integrated_Filing_Financials.xml")
    if not raw:
        return "no filing feed"
    links = [u for it in fromstring(raw.strip()).iter("item") if "/corporate/xbrl/INTEGRATED_FILING_" in (u := (it.findtext("link") or "").strip()) and u.startswith(nse.BASE)]
    n, bad = 0, 0
    with SessionLocal() as db:
        seen = list(store.kv_get(db, "xbrl_seen", []))
        known = set(db.scalars(select(Instrument.symbol)))
        for u in links[::-1]:
            if u in seen:
                continue
            try:
                res = parse_results(nse.fetch(u[len(nse.BASE):]) or b"<x/>")
                if res and res["symbol"] in known and store_results(db, res):
                    n += 1
            except httpx.HTTPError:      # network trouble: try this one again next time
                db.rollback()
                bad += 1
                continue
            except Exception:  # noqa: BLE001 - one odd filing must not block the rest
                db.rollback()
                bad += 1
            seen.append(u)
            store.kv_set(db, "xbrl_seen", seen[-3000:])
            time.sleep(.3)
        tot = db.scalar(select(func.count(func.distinct(Fundamental.symbol))).where(Fundamental.source.startswith("NSE filing")))
    return f"{n} new results, {bad} unreadable; {tot} companies so far"
