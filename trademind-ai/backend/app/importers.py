"""CSV/Excel/PDF-free importers for tradebooks, holdings, bank and mutual-fund statements, and fundamentals.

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
    "segment": ["segment"], "desc": ["description", "narration", "particulars", "remarks", "transaction remarks", "details", "transaction details"], "debit": ["debit", "withdrawal", "withdrawal amt.", "withdrawal amount", "withdrawal amount (inr )", "debit amount", "dr", "withdrawals"],
    "credit": ["credit", "deposit", "deposit amt.", "deposit amount", "deposit amount (inr )", "credit amount", "cr", "deposits"], "amount": ["amount", "amount (inr)", "transaction amount"],
    "scheme": ["scheme name", "scheme", "fund name", "mutual fund"], "units": ["units", "unit balance", "balance units", "closing units"], "invested": ["invested value", "invested amount", "cost value", "amount invested", "invested"], "folio": ["folio no.", "folio", "folio number", "folio no"],
}
NEED = {"tradebook": ["symbol", "side", "qty", "price", "date"], "holdings": ["symbol", "qty", "price"], "bank": ["date", "desc"], "mutualfund": ["scheme", "units"]}
MAX_ROWS = 100_000


class ImportProblem(ValueError):
    pass


def norm(h) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\n]+", " ", str(h if h is not None else "")).strip().lower())


def read_table(raw: bytes, name: str) -> list[list]:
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
        raise ImportProblem("PDF contract note support nahi hai. Broker se tradebook CSV/Excel mein download karein.")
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


def parse_tradebook(rows, resolve, source="import") -> tuple[list[dict], list[str]]:
    i, m = locate(rows, "tradebook")
    out, errs, cnt = [], [], Counter()
    for n, r in enumerate(rows[i + 1:], i + 2):
        if not any(x not in (None, "") for x in r):
            continue
        side = str(cell(r, m, "side") or "").strip().upper()
        side = "BUY" if side in ("B", "BUY", "PURCHASE") else "SELL" if side in ("S", "SELL", "SALE") else None
        q, p, d = dec(cell(r, m, "qty")), dec(cell(r, m, "price")), day(cell(r, m, "date"))
        seg = str(cell(r, m, "segment") or "").upper()
        if seg and any(x in seg for x in ("FO", "F&O", "FUT", "OPT", "CDS", "COM", "MCX")):
            errs.append(f"Row {n}: {seg} segment abhi support nahi (sirf equity)")
            continue
        if not side or q is None or p is None or not d or q <= 0 or p <= 0 or d > date.today():
            errs.append(f"Row {n}: side/quantity/price/date samajh nahi aaya, chhod diya")
            continue
        isin = str(cell(r, m, "isin") or "").strip().upper() or None
        sym = resolve(cell(r, m, "symbol"), isin, d)
        t = tm(cell(r, m, "time")) or (tm(cell(r, m, "date")) if ":" in str(cell(r, m, "date")) and tm(cell(r, m, "date")) != "00:00:00" else None)
        ex = str(cell(r, m, "exchange") or "NSE").strip().upper()
        ex = "BSE" if ex.startswith("B") else "NSE"
        tid = re.sub(r"\.0$", "", str(cell(r, m, "trade_id") or "").strip())
        if tid:
            k = ("id", ex, d, sym, side, tid)
        else:
            base = (ex, d, sym, side, canon(q), canon(p), t or "")
            cnt[base] += 1
            k = ("row", *base, cnt[base])
        ch, br = dec(cell(r, m, "charges")), dec(cell(r, m, "brokerage"))
        out.append(dict(symbol=sym, isin=isin, exchange=ex, side=side, qty=q, price=p, date=d, time=t, charges=ch, brokerage=br, strategy=(str(cell(r, m, "strategy")).strip()[:60] or None) if cell(r, m, "strategy") else None,
                        source=source, dedupe=h(*k)))
    if not out and not errs:
        raise ImportProblem("File mein koi trade nahi mila")
    return out, errs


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
