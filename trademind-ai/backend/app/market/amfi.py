"""Mutual fund NAVs from AMFI's published NAVAll.txt; NAV history from mfapi.in (free mirror of AMFI data)."""
from datetime import datetime
from decimal import Decimal, InvalidOperation

import httpx

from ..db import SessionLocal, upsert
from ..models import MFNav


def parse(text: str) -> list[dict]:
    out, house, cat, cols = {}, "", "", None
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line:
            continue
        p = line.split(";")
        if p[0] == "Scheme Code":
            cols = [c.strip() for c in p]
            continue
        if len(p) == 1:
            if "Schemes(" in line:
                cat = line[line.find("(") + 1:line.rfind(")")]
            else:
                house = line
            continue
        r = dict(zip(cols, p))
        try:
            nav, d = Decimal(r["Net Asset Value"]), datetime.strptime(r["Date"].strip(), "%d-%b-%Y").date()
        except (InvalidOperation, KeyError, ValueError):
            continue
        extra = " - ".join(x.strip() for x in (r.get("Plan", ""), r.get("Option", "")) if x.strip() and x.strip() != "-")
        isin = next((v for k, v in r.items() if k.startswith("ISIN Div Payout")), "")
        out[p[0]] = dict(code=p[0], isin=isin if isin.startswith("INF") else None, house=house, category=cat[:160], nav=nav,
                         name=(r["Scheme Name"].strip() + (f" - {extra}" if extra else ""))[:300], date=d)
    return list(out.values())


def update() -> str:
    r = httpx.get("https://www.amfiindia.com/spages/NAVAll.txt", timeout=60, follow_redirects=True)
    r.raise_for_status()
    rows = parse(r.text)
    if len(rows) < 1000:
        raise RuntimeError(f"AMFI file looks incomplete: {len(rows)} schemes")
    with SessionLocal() as db:
        upsert(db, MFNav, rows, ["code"])
        db.commit()
    return f"{len(rows)} schemes"


def nav_history(code: str) -> list[dict]:
    if not code.isdigit():
        raise ValueError("bad scheme code")
    r = httpx.get(f"https://api.mfapi.in/mf/{code}", timeout=30)
    r.raise_for_status()
    rows = [dict(date=str(datetime.strptime(x["date"], "%d-%m-%Y").date()), nav=float(x["nav"])) for x in r.json()["data"]]
    return [x for x in rows[::-1] if x["nav"] > 0]
