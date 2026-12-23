"""Importers for tradebooks (CSV, Excel, contract-note PDF), holdings, bank and mutual-fund statements, and fundamentals.

Re-importing the same file never creates duplicates: rows with an exchange trade id use it, other rows use their
content plus how many identical rows came before them in the file.
"""
import csv
import hashlib
import io
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal as D
from decimal import InvalidOperation

import pandas as pd

ALIAS = {
    "symbol": ["symbol", "tradingsymbol", "trading symbol", "stock symbol", "scrip", "scrip name", "instrument", "stock name", "company", "scrip/contract", "security name", "name"],
    "isin": ["isin", "isin code", "isin no"], "exchange": ["exchange", "exch", "exchange name"], "side": ["trade type", "side", "buy/sell", "type", "transaction type", "action", "order type", "b/s"],
    "qty": ["quantity", "qty", "qty.", "traded qty", "trade qty", "quantity available", "available quantity", "net qty", "holding quantity", "total quantity", "filled quantity"],
    "price": ["price", "trade price", "avg price", "rate", "traded price", "average price", "avg. price", "avg. cost", "average cost", "buy average", "avg cost", "average buy price", "avg trading price", "buy avg"],
    "date": ["trade date", "date", "order date", "transaction date", "txn date", "value date", "tran date", "execution date and time"], "time": ["order execution time", "trade time", "time", "execution time"],
    "trade_id": ["trade id", "trade no", "trade no.", "trade number", "exchange trade id"], "charges": ["total charges", "charges", "total taxes", "charges & taxes", "total charge"], "brokerage": ["brokerage"], "strategy": ["strategy", "tag"],
    "segment": ["segment"], "expiry": ["expiry date", "expiry"], "order_id": ["order id", "order no", "order no.", "order number"], "desc": ["description", "narration", "particulars", "remarks", "transaction remarks", "details", "transaction details"], "debit": ["debit", "withdrawal", "withdrawal amt.", "withdrawal amount", "withdrawal amount (inr )", "debit amount", "dr", "withdrawals"],
    "credit": ["credit", "deposit", "deposit amt.", "deposit amount", "deposit amount (inr )", "credit amount", "cr", "deposits"], "amount": ["amount", "amount (inr)", "transaction amount"],
    "scheme": ["scheme name", "scheme", "fund name", "mutual fund"], "units": ["units", "unit balance", "balance units", "closing units"], "invested": ["invested value", "invested amount", "cost value", "amount invested", "invested"], "folio": ["folio no.", "folio", "folio number", "folio no"],
}
NEED = {"tradebook": ["symbol", "side", "qty", "price", "date"], "holdings": ["symbol", "qty", "price"], "bank": ["date", "desc"], "mutualfund": ["scheme", "units"]}
MAX_ROWS = 100_000


class ImportProblem(ValueError):
    pass


def norm(h) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\n]+", " ", str(h if h is not None else "")).strip().lower())


def read_table(raw: bytes, name: str, password: str = "", kind: str = "") -> list[list]:
    if len(raw) > 20 * 2**20:
        raise ImportProblem("File 20 MB se badi hai")
    if name.lower().endswith((".xlsx", ".xlsm")) or raw[:2] == b"PK":
        import zipfile
        try:
            if sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(raw)).infolist()) > 300 * 2**20:
                raise ImportProblem("Excel file asamanya roop se badi hai")
            sheets = pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None, dtype=object)
        except (zipfile.BadZipFile, ValueError, KeyError) as e:
            raise ImportProblem(f"Excel file padhi nahi ja saki: {type(e).__name__}") from e
        return [r for df in sheets.values() for r in df.astype(object).where(df.notna(), None).values.tolist()][:MAX_ROWS]
    if raw[:4] == b"%PDF":
        if kind != "tradebook":
            raise ImportProblem("PDF sirf contract note (Tradebook) ke liye chalta hai. Baaki files CSV/Excel mein download karein.")
        return read_contract_note(raw, password)
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise ImportProblem("Purana .xls format hai. Excel mein kholkar .xlsx ya .csv mein save karein.")
    for enc in ("utf-8-sig", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            pass
    try:
        delim = csv.Sniffer().sniff(text[:4000], ",;\t|").delimiter
    except csv.Error:
        delim = ","
    return list(csv.reader(io.StringIO(text), delimiter=delim))[:MAX_ROWS]


def locate(rows, kind) -> tuple[int, dict]:
    """Find the header row (brokers put account details above it) and map its columns."""
    best = (0, {})
    for i, row in enumerate(rows[:60]):
        heads = [norm(c) for c in row]
        m = {}
        for f, al in ALIAS.items():
            for a in al:
                if a in heads:
                    m[f] = heads.index(a)
                    break
        if all(k in m for k in NEED[kind]) and (kind != "bank" or "amount" in m or "debit" in m or "credit" in m):
            return i, m
        if len(m) > len(best[1]):
            best = (i, m)
    miss = [k for k in NEED[kind] if k not in best[1]]
    raise ImportProblem(f"Header row nahi mila. Ye columns chahiye: {', '.join(NEED[kind])}. Nahi mile: {', '.join(miss) or 'amount'}.")


def dec(v) -> D | None:
    if v is None or (isinstance(v, float) and v != v):
        return None
    s = re.sub(r"[₹,\s]|Rs\.?|INR", "", str(v), flags=re.I)
    neg = s.startswith("(") and s.endswith(")")
    s = re.sub(r"(cr|dr)\.?$", "", s.strip("()"), flags=re.I)
    if s in ("", "-", "--"):
        return None
    try:
        x = D(s)
        return (-x if neg else x) if x.is_finite() else None
    except InvalidOperation:
        return None


def day(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    m = re.match(r"\d{4}-\d\d-\d\d|\d{1,2}[-/ ][A-Za-z]{3}[-/ ]\d{2,4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}", s)
    if not m:
        return None
    s = re.sub(r"[/. ]", "-", m[0]).title()
    for f in ("%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d-%m-%Y", "%d-%m-%y"):       # Indian day-first order
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def tm(v) -> str | None:
    m = re.search(r"(\d{1,2}):(\d\d)(?::(\d\d))?\s*([AaPp][Mm])?", str(v or ""))
    if not m:
        return None
    h = int(m[1]) % 12 + (12 if m[4].lower() == "pm" else 0) if m[4] else int(m[1])
    return f"{h:02d}:{m[2]}:{m[3] or '00'}" if h < 24 else None


def clean_symbol(s: str) -> str:
    s = str(s or "").strip().upper()
    s = re.sub(r"^(NSE|BSE)[:_]", "", s)
    return re.sub(r"-(EQ|BE|BZ|SM|ST|A|B|T|X)$", "", s)


def h(*a) -> str:
    return hashlib.sha256("|".join(str(x) for x in a).encode()).hexdigest()


def canon(x: D) -> str:
    return format(x.normalize(), "f")


class Resolver:
    """Maps broker names/ISINs to the NSE symbols used for prices."""

    def __init__(self, db):
        from sqlalchemy import select

        from .market.news import norm as nn
        from .market.store import _renamer
        from .models import Instrument
        ins = list(db.scalars(select(Instrument)))
        self.nn, self.syms = nn, {i.symbol for i in ins}
        self.isin, self.names, self.ren = {i.isin: i.symbol for i in ins if i.isin}, {nn(i.name): i.symbol for i in ins}, _renamer(db)

    def __call__(self, s, isin=None, d=None):
        if isin and isin in self.isin:
            return self.isin[isin]
        c = clean_symbol(s)
        if d:
            c = self.ren(c, d)
        return c if c in self.syms else self.names.get(self.nn(str(s)), c)


def cell(row, m, k):
    return row[m[k]] if k in m and m[k] < len(row) else None


FO_NAME = re.compile(r"\d(CE|PE)$|\d\d[A-Z]{3}(\d\d)?FUT$")


def parse_tradebook(rows, resolve, source="import", fo_resolve=None) -> tuple[list[dict], list[str], list[dict]]:
    i, m = locate(rows, "tradebook")
    fos = []
    out, errs, cnt = [], [], Counter()
    for n, r in enumerate(rows[i + 1:], i + 2):
        if not any(x not in (None, "") for x in r):
            continue
        side = str(cell(r, m, "side") or "").strip().upper()
        side = "BUY" if side in ("B", "BUY", "PURCHASE") else "SELL" if side in ("S", "SELL", "SALE") else None
        q, p, d = dec(cell(r, m, "qty")), dec(cell(r, m, "price")), day(cell(r, m, "date"))
        seg = str(cell(r, m, "segment") or "").upper()
        if seg and any(x in seg for x in ("CDS", "COM", "MCX", "CURRENCY")):
            errs.append(f"Row {n}: {seg} segment support nahi (sirf equity aur F&O)")
            continue
        raw_sym = str(cell(r, m, "symbol") or "").strip().upper()
        is_fo = any(x in seg for x in ("FO", "F&O", "FNO", "FUT", "OPT", "DERIV")) or bool(FO_NAME.search(re.sub(r"\s+", "", raw_sym))) and clean_symbol(raw_sym) not in getattr(resolve, "syms", ())
        if not side or q is None or p is None or not d or q <= 0 or p <= 0 or d > date.today():
            errs.append(f"Row {n}: side/quantity/price/date samajh nahi aaya, chhod diya")
            continue
        isin = str(cell(r, m, "isin") or "").strip().upper() or None
        t = tm(cell(r, m, "time")) or (tm(cell(r, m, "date")) if ":" in str(cell(r, m, "date")) and tm(cell(r, m, "date")) != "00:00:00" else None)
        ex = str(cell(r, m, "exchange") or "NSE").strip().upper()
        ex = "BSE" if ex.startswith("B") else "NSE"
        tid = re.sub(r"\.0$", "", str(cell(r, m, "trade_id") or "").strip())
        if is_fo:
            c = (fo_resolve or FoResolver())(raw_sym, d, ex, expiry=day(cell(r, m, "expiry")))
            if not c:
                errs.append(f"Row {n}: F&O contract {raw_sym[:40]} exchange ki file mein nahi mila, chhod diya")
                continue
        sym = c["contract"] if is_fo else resolve(raw_sym, isin, d)
        if tid:
            k = ("id", ex, d, sym, side, tid)
        else:
            base = (ex, d, sym, side, canon(q), canon(p), t or "")
            cnt[base] += 1
            k = ("row", *base, cnt[base])
        ch, br = dec(cell(r, m, "charges")), dec(cell(r, m, "brokerage"))
        if is_fo:
            fos.append(c | dict(exchange=ex, side=side, qty=q, price=p, date=d, time=t, charges=ch, order_id=re.sub(r"\.0$", "", str(cell(r, m, "order_id") or "").strip())[:40] or None, source=source, dedupe=h(*k)))
            continue
        out.append(dict(symbol=sym, isin=isin, exchange=ex, side=side, qty=q, price=p, date=d, time=t, charges=ch, brokerage=br, strategy=(str(cell(r, m, "strategy")).strip()[:60] or None) if cell(r, m, "strategy") else None,
                        source=source, dedupe=h(*k)))
    if not out and not errs and not fos:
        raise ImportProblem("File mein koi trade nahi mila")
    return out, errs, fos


class FoResolver:
    """Contract names -> exact contract, checked against the exchange's own daily contract file."""

    def __init__(self):
        self.exp, self.files = {}, 0

    def _file(self, d, ex):
        from .market import extra
        try:
            return extra.fo_near(d, ex)
        except Exception:  # noqa: BLE001 - offline: names that state their expiry still work
            return {}

    def __call__(self, name, d, ex="NSE", expiry=None, token=None) -> dict | None:
        from .engines.fo import MON, parse_name
        s = re.sub(r"^(OPTIDX|OPTSTK|FUTIDX|FUTSTK)[ _-]*", "", str(name or "").strip().upper())
        p = parse_name(s)
        pack = lambda x: {k: x[k] for k in ("contract", "underlying", "expiry", "strike", "opt")} | dict(strike=D(str(x["strike"])) if x["strike"] else None)  # noqa: E731
        if not token and p:
            e = expiry or p["expiry"] or self.exp.get((p["underlying"], p["month"]))
            if e and (e.year, e.month) == p["month"] and (p["strike"] is None or p["strike"] < 10**6):
                return pack(p | dict(expiry=e))
        f = self._file(d, ex)
        if token and (x := next((x for x in f.values() if x["token"] == token), None)):
            return pack(x)
        if p and (x := f.get(p["contract"])):
            if not p["expiry"]:
                self.exp[(p["underlying"], p["month"])] = x["expiry"]
            return pack(x)
        # Other spellings: UNDERLYING + date + strike + CE/PE in any common order
        t = re.sub(r"[ _/-]+", " ", s)
        t = re.sub(r"\bCALL\b", "CE", re.sub(r"\bPUT\b", "PE", t.replace("₹", "")))
        mon = "|".join(MON)
        tail = r" ?(?:(?P<k>\d+(?:\.\d+)?) ?(?P<o>CE|PE)|FUT)?$"
        for pat in (rf"^(?P<u>.+?) ?(?P<y>\d\d)(?P<m>{mon})(?P<d>\d\d)" + tail, rf"^(?P<u>.+?) ?(?P<d>\d\d?) ?(?P<m>{mon})[A-Z]* ?(?P<y>20\d\d|\d\d)" + tail, rf"^(?P<u>.+?) (?P<d>\d\d?) (?P<m>{mon})" + tail, rf"^(?P<u>.+?) (?P<m>{mon})[A-Z]* ?(?P<y>20\d\d)" + tail):
            if not (g := re.match(pat, t)):
                continue
            g = g.groupdict()
            u, o, k = g["u"].strip(), g["o"], float(g["k"]) if g["k"] else None
            hit = [x for x in f.values() if x["underlying"] == u and x["opt"] == o and x["strike"] == k and x["expiry"].month == MON.index(g["m"]) + 1 and (not g.get("d") or x["expiry"].day == int(g["d"])) and (not g.get("y") or x["expiry"].year % 100 == int(g["y"]) % 100) and (not expiry or x["expiry"] == expiry)]
            if hit and (g.get("d") or len(hit) == 1):
                return pack(min(hit, key=lambda x: x["expiry"]))
        return None


def read_contract_note(raw: bytes, password="") -> list[list]:
    """Trade rows of a digital (text) contract note. Scanned images have no text and are refused."""
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    from pdfplumber.utils.exceptions import PdfminerException
    try:
        pdf = pdfplumber.open(io.BytesIO(raw), password=password or "")
    except Exception as e:  # noqa: BLE001
        if isinstance(e, PDFPasswordIncorrect) or isinstance(e, PdfminerException) and e.args and isinstance(e.args[0], PDFPasswordIncorrect):
            raise ImportProblem("PDF par password hai. Password box mein daalein (zyadatar brokers mein PAN, capital letters). App ise save nahi karta.") from e
        raise ImportProblem("PDF padhi nahi ja saki") from e
    pats = dict(order_id=r"^order (no|number|id)", trade_id=r"^trade (no|number|id)", time=r"^trade time", symbol=r"(security|contract).*(desc|name)|^security|^contract|^scrip", side=r"buy.*sell|^b ?/ ?s$", qty=r"^(quantity|qty)", gross=r"(gross|trade).*(rate|price)|^(rate|price)\b", isin=r"^isin")
    out, text, cur = [], "", None
    with pdf:
        if len(pdf.pages) > 80:
            raise ImportProblem("PDF bahut badi hai (80 page se zyada)")
        for pg in pdf.pages:
            text += "\n" + (pg.extract_text() or "")
            for tb in pg.extract_tables():
                for row in tb:
                    cells = [re.sub(r"\s+", " ", str(x or "")).strip() for x in row]
                    low = [x.lower() for x in cells]
                    m = {k: next((i for i, x in enumerate(low) if re.search(p, x)), None) for k, p in pats.items()}
                    if all(m[k] is not None for k in ("symbol", "side", "qty", "gross")):
                        cur = (len(cells), m)
                        continue
                    if not cur or len(cells) != cur[0]:
                        continue
                    g = lambda k: cells[cur[1][k]] if cur[1][k] is not None else ""  # noqa: B023,E731
                    side, q, p = g("side").upper()[:1], dec(g("qty")), dec(g("gross"))
                    if side in ("B", "S") and q and p:
                        s = g("symbol").upper()
                        isin = re.search(r"\bIN[A-Z0-9]{10}\b", s + " " + g("isin").upper())
                        s = re.sub(r"[ /(-]*\bIN[A-Z0-9]{10}\b[ )]*", "", s).strip(" -/")
                        s = re.sub(r"\s*-\s*(EQ|BE|BZ|SM|ST)$", "", s)
                        out.append([s, isin[0] if isin else "", side, abs(q), p, None, g("time"), g("trade_id"), g("order_id")])
    if not text.strip():
        raise ImportProblem("Is PDF mein text nahi hai (scan/photo). Broker se original digital contract note ya tradebook CSV lein.")
    d = re.search(r"trade date\s*:?\s*(\d{1,2}[-/. ][A-Za-z0-9]{2,3}[-/. ]\d{2,4}|\d{4}-\d\d-\d\d)", text, re.I)
    d = day(d[1]) if d else None
    if not d or not out:
        raise ImportProblem("Contract note ka layout samajh nahi aaya. Broker se tradebook CSV/Excel import karein.")
    for r in out:
        r[5] = d
    return [["symbol", "isin", "side", "qty", "price", "trade date", "trade time", "trade no", "order no"], *out]


def parse_fund_portfolio(raw: bytes, name: str) -> list[dict]:
    """AMC monthly portfolio workbook -> one entry per sheet that lists ISINs with their % of net assets."""
    if raw[:2] != b"PK":
        raise ImportProblem("AMC ki monthly portfolio .xlsx file chahiye (purani .xls ko Excel mein .xlsx save karein)")
    import zipfile
    try:
        if sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(raw)).infolist()) > 300 * 2**20:
            raise ImportProblem("Excel file asamanya roop se badi hai")
        sheets = pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None, dtype=object)
    except (zipfile.BadZipFile, ValueError, KeyError) as e:
        if isinstance(e, ImportProblem):
            raise
        raise ImportProblem("Excel file padhi nahi ja saki") from e
    out = []
    for sh, df in sheets.items():
        rows = df.astype(object).where(df.notna(), None).values.tolist()
        hd = next((i for i, r in enumerate(rows[:40]) if any(norm(x).startswith("isin") for x in r) and any("%" in norm(x) or "net assets" in norm(x) or "to nav" in norm(x) for x in r)), None)
        if hd is None:
            continue
        head = [norm(x) for x in rows[hd]]
        ii = next(i for i, x in enumerate(head) if x.startswith("isin"))
        pi = next((i for i, x in enumerate(head) if re.search(r"%.*(nav|net asset|aum|assets)|(nav|net asset|aum).*%", x)), None) or next(i for i, x in enumerate(head) if "%" in x or "net assets" in x)
        ni = next((i for i, x in enumerate(head) if re.search(r"name|instrument|issuer|security", x) and i != ii), None)
        si = next((i for i, x in enumerate(head) if re.search(r"industry|sector|rating", x)), None)
        got = {}
        for r in rows[hd + 1:]:
            isin, p = str(r[ii] or "").strip().upper(), dec(str(r[pi]).replace("%", "")) if r[pi] is not None else None
            if not re.fullmatch(r"IN[A-Z0-9]{10}", isin) or p is None or p <= 0:
                continue
            o = got.setdefault(isin, dict(isin=isin, name=re.sub(r"\s+", " ", str(r[ni] or isin)).strip()[:200] if ni is not None else isin, industry=str(r[si] or "")[:120] if si is not None else "", pct=D(0)))
            o["pct"] += p
        tot = sum((x["pct"] for x in got.values()), D(0))
        if len(got) < 3:
            continue
        if tot <= D("1.5"):                  # the sheet stores 0.0734 for 7.34%
            for x in got.values():
                x["pct"] *= 100
            tot *= 100
        if tot > 110:
            continue
        title = next((re.sub(r"\s+", " ", str(x)).strip() for r in rows[:hd] for x in r if x and re.search(r"fund|scheme|etf", str(x), re.I) and "mutual fund" != norm(x)[-11:]), str(sh))
        out.append(dict(sheet=str(sh), fund=title[:200], total_pct=tot, rows=list(got.values())))
    if not out:
        raise ImportProblem("Is file mein ISIN aur '% to NAV' wali koi sheet nahi mili")
    return out


def parse_holdings(rows, resolve, source="import") -> tuple[list[dict], list[str]]:
    i, m = locate(rows, "holdings")
    out, errs = {}, []
    for n, r in enumerate(rows[i + 1:], i + 2):
        s = cell(r, m, "symbol")
        if s in (None, "") or norm(s) in ("total", "grand total"):
            continue
        q, p = dec(cell(r, m, "qty")), dec(cell(r, m, "price"))
        if q is None or p is None or q <= 0 or p < 0:
            errs.append(f"Row {n}: quantity/average price samajh nahi aaya")
            continue
        isin = str(cell(r, m, "isin") or "").strip().upper() or None
        sym = resolve(s, isin)
        if sym in out:
            o = out[sym]
            o["avg_price"] = (o["avg_price"] * o["qty"] + p * q) / (o["qty"] + q)
            o["qty"] += q
        else:
            out[sym] = dict(symbol=sym, isin=isin, qty=q, avg_price=p, source=source, as_of=date.today())
    return list(out.values()), errs


CATEGORY = [("Salary", r"salary|payroll"), ("EMI / Loan", r"\bemi\b|loan|nach.*(fin|bank)"), ("Rent", r"\brent\b"), ("Food", r"swiggy|zomato|restaurant|blinkit|zepto|bigbasket|grocer|dmart"),
            ("Travel & fuel", r"petrol|fuel|uber|ola\b|irctc|rapido|indigo|hpcl|bpcl|fastag"), ("Utilities", r"electric|bescom|airtel|jio|broadband|gas\b|water|recharge|vodafone"), ("Insurance", r"insur|lic\b|premium"),
            ("Investment", r"zerodha|groww|upstox|mutual fund|\bsip\b|bse ?star|icclgroww|indian clearing|angel one|dhan\b"), ("Cash", r"\batm\b|cash wdl"), ("Shopping", r"amazon|flipkart|myntra|ajio"), ("Health", r"hospital|pharm|medic|apollo"), ("Interest / Dividend", r"interest|dividend"), ("Card payment", r"credit card|cc payment|cred\b")]


def parse_bank(rows) -> tuple[list[dict], list[str]]:
    i, m = locate(rows, "bank")
    out, errs, cnt = [], [], Counter()
    for n, r in enumerate(rows[i + 1:], i + 2):
        d = day(cell(r, m, "date"))
        if not d:
            continue
        dr, cr, am = dec(cell(r, m, "debit")), dec(cell(r, m, "credit")), dec(cell(r, m, "amount"))
        if am is not None and dr is None and cr is None:
            t = norm(cell(r, m, "side")) + str(cell(r, m, "amount")).lower()
            dr, cr = (abs(am), None) if am < 0 or "dr" in t or "debit" in t else (None, am)
        amt, kind = (cr, "income") if cr else (dr, "expense") if dr else (None, None)
        if not amt or amt <= 0:
            errs.append(f"Row {n}: amount nahi mila")
            continue
        note = re.sub(r"\s+", " ", str(cell(r, m, "desc") or ""))[:300]
        cat = next((c for c, p in CATEGORY if re.search(p, note, re.I)), "Other")
        if cat in ("Investment", "Card payment") or re.search(r"self transfer|own account", note, re.I):
            kind = "transfer"             # moving own money is neither income nor spending
        base = (d, kind, canon(amt), note)
        cnt[base] += 1
        out.append(dict(date=d, kind=kind, category=cat, amount=amt, note=note, essential=cat in ("EMI / Loan", "Rent", "Food", "Utilities", "Insurance", "Health"), dedupe=h("bank", *base, cnt[base])))
    return out, errs


def parse_mf(rows, find) -> tuple[list[dict], list[str]]:
    i, m = locate(rows, "mutualfund")
    out, errs = [], []
    for n, r in enumerate(rows[i + 1:], i + 2):
        s = cell(r, m, "scheme")
        if s in (None, "") or norm(s).startswith("total"):
            continue
        u, inv = dec(cell(r, m, "units")), dec(cell(r, m, "invested"))
        hit = find(str(s), str(cell(r, m, "isin") or "").strip())
        if not u or u <= 0 or inv is None:
            errs.append(f"Row {n}: units ya invested amount nahi mila")
        elif not hit:
            errs.append(f"Row {n}: AMFI list mein scheme match nahi hui: {s}. Mutual Funds page se manually add karein.")
        else:
            out.append(dict(code=hit.code, name=hit.name, units=u, invested=inv, folio=str(cell(r, m, "folio") or "")[:40]))
    return out, errs


def parse_fundamentals(raw: bytes, name: str) -> list[dict]:
    """Columns: symbol, period (A/Q/P), period_end, field, value [, source]."""
    from .engines.fundamentals import FIELDS
    rows = read_table(raw, name)
    head = [norm(c) for c in rows[0]] if rows else []
    if not {"symbol", "period", "period end", "field", "value"} <= set(head):
        raise ImportProblem("Columns chahiye: symbol, period, period_end, field, value")
    out = {}
    for n, r in enumerate(rows[1:], 2):
        x = dict(zip(head, r))
        d, v = day(x["period end"]), dec(x["value"])
        if x["field"] not in FIELDS or x["period"] not in ("A", "Q", "P") or not d or v is None:
            raise ImportProblem(f"Row {n} galat hai. Allowed fields: {', '.join(FIELDS)}")
        k = (clean_symbol(x["symbol"]), x["period"], d, x["field"])
        out[k] = dict(symbol=k[0], period=k[1], period_end=d, field=k[3], value=float(v), source=(x.get("source") or "User import")[:60])
    return list(out.values())
