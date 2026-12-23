"""End-of-day data from the report files NSE publishes on nsearchives.nseindia.com.

These are the exchange's own daily reports (bhavcopy, index close, PR bundle, RSS). We read them once per
day, slowly, and store them locally. nseindia.com's private JSON endpoints are deliberately not used.
"""
import csv
import io
import re
import time
import zipfile
from datetime import date, datetime

import httpx

from ..config import CACHE_DIR

BASE = "https://nsearchives.nseindia.com"
SERIES = {"EQ", "BE", "BZ", "SM", "ST"}
UA = {"User-Agent": "Mozilla/5.0 (personal research; low volume)"}


def fetch(path: str, name: str | None = None) -> bytes | None:
    """GET a file; None when NSE has not published it (404: holiday or not ready yet)."""
    cached = CACHE_DIR / name if CACHE_DIR and name else None
    if cached and cached.exists():
        return cached.read_bytes()
    last = None
    for attempt in range(3):
        try:
            r = httpx.get(BASE + path, headers=UA, timeout=45, follow_redirects=True)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            if cached:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(r.content)
            return r.content
        except httpx.HTTPError as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"NSE download failed: {path}: {last}")


def num(v) -> float | None:
    v = (v or "").strip().replace(",", "")
    try:
        return float(v)
    except ValueError:
        return None


def pdate(v: str) -> date | None:
    v = (v or "").strip()
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y", "%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(v.title(), f).date()
        except ValueError:
            pass
    return None


def rows(raw: bytes) -> list[dict]:
    text = raw.decode("utf-8", "replace").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", " ")   # some files carry stray CRs
    rd = csv.reader(text.split("\n"))
    head = [h.strip() for h in next(rd)]
    return [dict(zip(head, (c.strip() for c in r))) for r in rd if len(r) >= max(2, len(head) - 1)]


def parse_bhav(raw: bytes) -> list[dict]:
    best: dict[str, dict] = {}
    for r in rows(raw):
        if r.get("SERIES") not in SERIES:
            continue
        o, h, l, c = (num(r[k]) for k in ("OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE"))
        if not (o and h and l and c):
            continue
        rec = dict(symbol=r["SYMBOL"], date=pdate(r["DATE1"]), open=o, high=h, low=l, close=c,
                   prev_close=num(r["PREV_CLOSE"]), volume=int(num(r["TTL_TRD_QNTY"]) or 0),
                   turnover=(num(r["TURNOVER_LACS"]) or 0) * 1e5, trades=int(num(r["NO_OF_TRADES"]) or 0),
                   deliv_pct=num(r.get("DELIV_PER")))
        if rec["symbol"] not in best or rec["volume"] > best[rec["symbol"]]["volume"]:
            best[rec["symbol"]] = rec
    return list(best.values())


def parse_indices(raw: bytes) -> list[dict]:
    out = {}
    for r in rows(raw):
        c, d = num(r["Closing Index Value"]), pdate(r["Index Date"])
        if c is None or d is None:
            continue
        name = re.sub(r"\s+", " ", r["Index Name"]).upper()
        out[name] = dict(name=name, date=d, open=num(r["Open Index Value"]), high=num(r["High Index Value"]),
                         low=num(r["Low Index Value"]), close=c, volume=num(r["Volume"]),
                         turnover=num(r["Turnover (Rs. Cr.)"]), pe=num(r["P/E"]), pb=num(r["P/B"]),
                         div_yield=num(r["Div Yield"]))
    return list(out.values())


def parse_purpose(p: str) -> dict:
    """Turn an NSE corporate-action purpose into kind/factor/amount. Unknown text stays 'other' (never guessed)."""
    u = re.sub(r"\s+", " ", p.upper())
    factor, amount, kind = None, None, "other"
    m = re.search(r"BONUS\s*-?\s*(\d+)\s*:\s*(\d+)", u)
    if m and "DEBENTURE" not in u and "PREF" not in u:
        a, b = int(m[1]), int(m[2])
        if a and b:
            kind, factor = "bonus", b / (a + b)
    m = re.search(r"(?:SPL\w*|SUB-?\s?DIV\w*|SPLIT).*?(\d+(?:\.\d+)?)\s*(?:/-)?\D*?TO\D*?(\d+(?:\.\d+)?)", u)
    if m and float(m[2]) and float(m[1]) > float(m[2]):
        kind, factor = "split", (factor or 1) * float(m[2]) / float(m[1])
    if re.search(r"DIV|INTDV|SPDV", u) and "SUB" not in u:
        am = [float(x) for x in re.findall(r"(?:RS\.?|RE\.?|₹|&)\s*-?\s*(\d*\.?\d+)", u)]
        if am and kind == "other":
            kind, amount = "dividend", round(sum(am), 4)
        elif kind == "other":
            kind = "dividend"
    if kind == "other" and re.search(r"RIGHT|RGHT|RHTS", u):
        kind = "rights"
    return dict(kind=kind, factor=factor, amount=amount)


def _member(z: zipfile.ZipFile, prefix: str) -> bytes | None:
    n = next((n for n in z.namelist() if n.lower().startswith(prefix) and re.match(rf"{prefix}\d", n.lower())), None)
    return z.read(n) if n else None


def parse_pr(raw: bytes) -> dict:
    """PR bundle: corporate actions, board meetings, market cap, price-band hits."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    out = {"actions": [], "meetings": [], "mcap": {}, "bands": {}}
    seen = set()
    if b := _member(z, "bc"):
        for r in rows(b):
            ex = pdate(r.get("EX_DT", ""))
            if r["SERIES"] not in SERIES or not ex:
                continue
            p = re.sub(r"\s+", " ", r["PURPOSE"]).strip()[:200]
            if (r["SYMBOL"], ex, p) not in seen:
                seen.add((r["SYMBOL"], ex, p))
                out["actions"].append(dict(symbol=r["SYMBOL"], ex_date=ex, purpose=p) | parse_purpose(p))
    if b := _member(z, "bm"):
        for line in b.decode("utf-8", "replace").splitlines()[1:]:
            m = re.match(r"(.+?)\s+(\S+)\s+:\s+(\d\d-\w{3}-\d{4})\s+:\s+(.*)", line)
            if m and (d := pdate(m[3])):
                out["meetings"].append(dict(name=m[1], symbol=m[2], date=d, purpose=m[4].strip()))
    if b := _member(z, "mcap"):
        for r in rows(b):
            v = num(next((v for k, v in r.items() if k.startswith("Market Cap")), ""))
            if v and r["Series"] in SERIES:
                out["mcap"][r["Symbol"]] = v
    if b := _member(z, "bh"):
        out["bands"] = {r["SYMBOL"]: r["HIGH/LOW"] for r in rows(b) if r["SERIES"] in SERIES}
    return out


def day_files(d: date) -> tuple[bytes | None, bytes | None]:
    s = d.strftime("%d%m%Y")
    return (fetch(f"/products/content/sec_bhavdata_full_{s}.csv", f"sec_bhavdata_full_{s}.csv"),
            fetch(f"/content/indices/ind_close_all_{s}.csv", f"ind_close_all_{s}.csv"))


def pr_file(d: date) -> bytes | None:
    return fetch(f"/archives/equities/bhavcopy/pr/PR{d:%d%m%y}.zip", f"PR{d:%d%m%y}.zip")


def masters() -> dict:
    eq = rows(fetch("/content/equities/EQUITY_L.csv"))
    n5 = rows(fetch("/content/indices/ind_nifty500list.csv"))
    tm = rows(fetch("/content/indices/ind_niftytotalmarket_list.csv") or b"Company Name,Industry,Symbol,Series,ISIN Code\n")
    ind = {r["Symbol"]: r["Industry"] for r in tm + n5}
    n5s = {r["Symbol"] for r in n5}
    ins = [dict(symbol=r["SYMBOL"], name=r["NAME OF COMPANY"][:200], isin=r["ISIN NUMBER"], industry=ind.get(r["SYMBOL"]),
                listing_date=pdate(r["DATE OF LISTING"]), face_value=num(r["FACE VALUE"]),
                nifty500=r["SYMBOL"] in n5s, active=True) for r in eq]
    changes = {}
    for line in fetch("/content/equities/symbolchange.csv").decode("latin-1").splitlines()[1:]:
        p = line.rsplit(",", 3)
        if len(p) == 4 and (d := pdate(p[3])) and p[1] != p[2]:
            changes[(p[1].strip(), p[2].strip())] = d
    return {"instruments": ins, "changes": [dict(old=a, new=b, date=d) for (a, b), d in changes.items()]}
