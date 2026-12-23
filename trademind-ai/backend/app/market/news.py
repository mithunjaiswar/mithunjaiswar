"""News ingestion and rule-based reading. Official filings and press headlines stay clearly separated.

The rules only describe what KIND of event it is and what to check. They never predict a price.
"""
import hashlib
import html
import re
from datetime import datetime, timedelta

import httpx
from defusedxml.ElementTree import fromstring
from sqlalchemy import delete, select

from ..db import SessionLocal
from ..models import Instrument, News
from . import nse
from .calendar import now_ist

FEEDS = [
    ("NSE announcements", True, nse.BASE + "/content/RSS/Online_announcements.xml"),
    ("SEBI", True, "https://www.sebi.gov.in/sebirss.xml"),
    ("RBI", True, "https://www.rbi.org.in/pressreleases_rss.xml"),
    ("Economic Times", False, "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    ("Mint", False, "https://www.livemint.com/rss/markets"),
]
R = lambda cat, sent, imp, pat, pos, neg, check, short, long: dict(cat=cat, sent=sent, imp=imp, pat=re.compile(pat, re.I), pos=pos, neg=neg, check=check, short=short, long=long)  # noqa: E731
RULES = [
    R("litigation", "negative", 3, r"\b(raid|search and seizure|fraud|insolvency|nclt|cirp|default in payment|defaults? on|arrest|litigation|penalt|fine imposed|show cause|tax demand|demand notice|prosecution)",
      "Agar rakam company ke size ke mukable chhoti ho ya appeal mein raahat mile to asar seemit reh sakta hai.", "Jurmana, reputation nuksaan aur management ka dhyan bhatakna.",
      ["Rakam kitni hai, net profit ka kitna %?", "Company appeal kar rahi hai?", "Pehle bhi aisa hua hai?"], "Volatility badh sakti hai", "Case ke nateeje par nirbhar"),
    R("governance", "negative", 3, r"resignation of (the )?(statutory )?auditor|auditor.{0,30}resign|resign.{0,40}(cfo|ceo|chief|managing director|independent director)|qualified opinion|pledge (of|creat)|encumbrance",
      "Kabhi-kabhi badlaav routine ya umar ki wajah se hota hai.", "Achanak resignation ya pledge governance ki chinta badhata hai.", ["Resignation letter mein wajah kya likhi hai?", "Naya vyakti kab aayega?", "Pledge % kitna ho gaya?"], "Sentiment kamzor ho sakta hai", "Pattern repeat ho to gambhir"),
    R("rating", "neutral", 2, r"credit rating", "Rating upgrade se borrowing cost ghat sakta hai.", "Downgrade ka matlab lenders ko risk dikh raha hai.", ["Upgrade, downgrade ya reaffirm?", "Outlook kya hai?"], "Aam taur par seemit", "Borrowing cost par asar"),
    R("results", "neutral", 3, r"financial result|q[1-4] result|quarterly result|(net )?profit (rises|falls|jumps|up|down|surges|slips)|earnings",
      "Revenue aur margin dono badhe ho to positive.", "Ek baar ki income (one-off) se profit bada dikh sakta hai.", ["YoY aur QoQ dono dekhein", "Margin badha ya ghata?", "One-time income/expense hai?", "Management guidance kya hai?"], "Result wale din volatility aam hai", "Growth trend tay karta hai"),
    R("order_win", "positive", 3, r"(bag|receiv|secur|award|win|won|letter of (award|intent|acceptance)).{0,60}(order|contract|project)|(order|contract)s? (worth|win|received)|receipt of order|awarding of order",
      "Future revenue improve ho sakta hai.", "Execution delay, kam margin ya payment mein deri.", ["Contract ki value kitni hai?", "Annual revenue ke mukable kitna bada hai?", "Kitne saal mein execute hoga?", "Profit margin kya ho sakta hai?", "Kya market mein news already priced in hai?"], "Sentiment positive ho sakta hai", "Execution aur margin par nirbhar"),
    R("capital_return", "positive", 2, r"buy-?\s?back|bonus (issue|share)|interim dividend|final dividend|special dividend|declar.{0,20}dividend|recommend.{0,20}dividend",
      "Company ke paas cash hone ka sanket.", "Bonus/split se company ki value nahi badhti; dividend ex-date par price utna adjust hota hai.", ["Dividend yield kitna banta hai?", "Record/ex-date kya hai?", "Paisa free cash flow se aa raha hai?"], "Ex-date par price adjust hoga", "Cash flow majboot ho to hi achha"),
    R("fund_raise", "neutral", 2, r"rights issue|preferential (issue|allotment)|\bqip\b|qualified institution|raising of funds|fund rais|ncd|debenture",
      "Growth ke liye paisa milega.", "Naye shares se hissa patla (dilution) ya karz badhega.", ["Kis price par issue ho raha hai?", "Paisa kahan lagega?", "Dilution kitna %?"], "Issue price ke aas-paas price atak sakta hai", "Paise ke istemaal par nirbhar"),
    R("mna", "neutral", 3, r"acqui(re|sition)|merger|amalgamat|demerger|scheme of arrangement|joint venture|slump sale|divest",
      "Naya market ya synergy mil sakta hai.", "Zyada keemat, karz ya integration ki dikkat.", ["Kitne mein khareeda, valuation kya hai?", "Paisa cash, karz ya shares se?", "Related party deal to nahi?"], "Deal price par nirbhar", "Integration safal ho tabhi fayda"),
    R("expansion", "positive", 2, r"capacity (expansion|addition)|commission(ed|ing) of|commence.{0,20}(production|operations)|new (plant|facility)|capex|expansion", "Production aur sales badh sakti hai.", "Demand kam hui to fixed cost bojh banega.",
      ["Capex kitna, paisa kahan se?", "Utilisation abhi kitna hai?"], "Seemit", "Capacity bharne par nirbhar"),
    R("regulatory", "neutral", 2, r"usfda|form 483|warning letter|sebi order|\border in the matter|regulatory (action|order)|rbi (order|penalt|direction)|import alert|action\(s\) (initiated|taken)", "Clear observation ya approval ho to positive.", "Kaarobar par rok ya compliance cost.",
      ["Kis unit/product par asar hai?", "Us unit se revenue ka kitna % aata hai?"], "Volatility sambhav", "Samadhan ke time par nirbhar"),
    R("macro", "neutral", 2, r"\b(repo rate|inflation|cpi|gdp|fed|crude|rupee|fii|budget|monetary policy|tariff)\b", "Market sentiment ko sahara mil sakta hai.", "Bahari jhatke se poora market gir sakta hai.", ["Aapke stocks ka is factor se seedha sambandh hai?"], "Poore market par asar", "Trend bane to hi matter karta hai"),
    R("management", "neutral", 1, r"appointment|re-?appoint|change in (director|management|key managerial)|cessation", "Anubhavi leader se fayda.", "Baar-baar badlaav asthirta ka sanket.", ["Kaun gaya, kaun aaya, kyun?"], "Aam taur par seemit", "Leadership quality par nirbhar"),
]
ROUTINE = re.compile(r"trading window|newspaper|loss of share cert|duplicate share|certificate under|regulation 74|investor (meet|presentation|conference)|analyst|esop|esos|allotment of (equity )?shares|shareholders? meeting|postal ballot|e-?voting|scrutinizer|closure of|book closure|daily (buy|report)|change in registered|xbrl", re.I)
RUMOUR = re.compile(r"\b(sources?|reportedly|likely to|may|in talks|exploring|buzz|speculat|rumou?r|could|said to)\b", re.I)
OPINION = re.compile(r"stocks? to (buy|watch|sell)|target price|trading guide|recommend|top picks|multibagger|technical (view|picks)|buy or sell|how to trade", re.I)


def amount_cr(t: str) -> float | None:
    """Largest rupee amount mentioned, in crore."""
    best = None
    for m in re.finditer(r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\b|lakhs?|lacs?|million|billion|/-)?", t, re.I):
        try:
            v = float(m[1].replace(",", ""))
        except ValueError:
            continue
        u = (m[2] or "").lower()
        cr = v if u.startswith("cr") else v / 100 if u.startswith("la") else v / 10 if u.startswith("mil") else v * 100 if u.startswith("bil") else v / 1e7
        best = max(best or 0, cr)
    return round(best, 2) if best and best >= .005 else None


def classify(headline: str, body: str = "", official=False, mcap: float | None = None) -> dict:
    t = f"{headline} {body}"
    if OPINION.search(headline) and not official:
        return dict(category="opinion", sentiment="neutral", importance=1, analysis=dict(status="opinion", reasoning="Ye kisi analyst ki raay hai, khabar nahi. Ise trade ka aadhar na banayein."))
    rule = next((r for r in RULES if r["pat"].search(t)), None)
    routine = bool(ROUTINE.search(t))
    if not rule or (routine and rule["imp"] < 3):
        return dict(category="routine" if routine or official else "general", sentiment="neutral", importance=0 if routine else 1,
                    analysis=dict(status="official" if official else "press", reasoning="Routine filing hai, aam taur par price par bada asar nahi." if routine else "Is khabar ka asar rules se tay nahi ho saka. Khud padhkar samjhein."))
    sent, imp, why = rule["sent"], rule["imp"], []
    if rule["cat"] in ("results", "rating", "regulatory"):
        pos, neg = re.search(r"\b(upgrad|rise|rises|jump|surge|beat|approval|zero observation|no observation)", t, re.I), re.search(r"\b(downgrad|fall|falls|drop|slip|plunge|miss|warning|penalt|import alert)", t, re.I)
        sent = "positive" if pos and not neg else "negative" if neg and not pos else "neutral"
    amt = amount_cr(t)
    size = None
    if amt and mcap:
        size = amt / (mcap / 1e7) * 100
        why.append(f"Rakam ₹{amt:,.0f} Cr, company ke market cap ka {size:.2f}%.")
        if size < .5:
            imp = min(imp, 1)
            why.append("Company ke size ke mukable chhoti hai, asar seemit ho sakta hai.")
        elif size > 5:
            why.append("Company ke size ke mukable badi hai.")
    rum = bool(RUMOUR.search(headline)) and not official
    return dict(category=rule["cat"], sentiment=sent, importance=imp, analysis=dict(
        status="rumour" if rum else "official" if official else "press", positive=rule["pos"], downside=rule["neg"], check=rule["check"], short_term=rule["short"], long_term=rule["long"], amount_cr=amt, size_pct=round(size, 2) if size else None,
        uncertainty="High: khabar confirm nahi hai" if rum else "Medium: official filing hai, par asar baad mein pata chalega" if official else "Medium-high: press report hai, company filing se milayein",
        reasoning=" ".join(why) or "Event ke prakar ke aadhar par; rakam ya company size se tulna available nahi.", view="Further verification required."))


def norm(s):
    s = re.sub(r"\b(limited|ltd|the|company|co|india|corporation|corp)\b\.?", "", html.unescape(s or "").lower())
    return re.sub(r"[^a-z0-9]", "", s)


def ptime(s: str) -> datetime | None:
    s = re.sub(r"\s+", " ", (s or "").replace(",", " ")).strip()
    tz = None
    if m := re.search(r"([+-]\d{4}|GMT|UTC)$", s):
        tz, s = m[1], s[:m.start()].strip()
    s = re.sub(r"^[A-Za-z]{3} (?=\d)", "", s)
    for f in ("%d-%b-%Y %H:%M:%S", "%d %b %Y %H:%M:%S", "%d %b %Y %H:%M", "%d %b %Y"):
        try:
            d = datetime.strptime(s, f)
            return d + timedelta(hours=5, minutes=30) if tz in ("GMT", "UTC", "+0000") else d       # stored as IST
        except ValueError:
            pass
    return None


def parse_feed(raw: bytes) -> list[dict]:
    root = fromstring(raw.lstrip(b"\xef\xbb\xbf").strip())
    out = []
    for it in root.iter("item"):
        g = lambda k: (it.findtext(k) or "").strip()  # noqa: E731
        clean = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()  # noqa: E731
        link = g("link")
        out.append(dict(title=clean(g("title")), body=clean(g("description"))[:1200], link=link if link.startswith("http") else "", at=ptime(g("pubDate"))))
    return out


def update() -> str:
    msgs = []
    with SessionLocal() as db:
        ins = list(db.scalars(select(Instrument)))
        by = {norm(i.name): i for i in ins}
        names = sorted(((norm(i.name), i) for i in ins if i.nifty500 and len(norm(i.name)) >= 6), key=lambda x: -len(x[0]))
        seen = set(db.scalars(select(News.key)))
        now = now_ist().replace(tzinfo=None)
        for src, official, url in FEEDS:
            try:
                r = httpx.get(url, headers=nse.UA, timeout=40, follow_redirects=True)
                r.raise_for_status()
                items = parse_feed(r.content)
            except Exception as e:  # noqa: BLE001 - one dead feed must not stop the others
                msgs.append(f"{src}: FAILED {type(e).__name__}")
                continue
            n = 0
            for it in items:
                if not it["at"] or it["at"] > now + timedelta(hours=1) or it["at"] < now - timedelta(days=30):
                    continue          # undated or old items are never shown as new
                co = None
                if src == "NSE announcements":
                    co = by.get(norm(it["title"]))
                    txt, _, subj = it["body"].partition("|SUBJECT:")
                    head, body = f"{it['title']}: {subj.strip() or txt[:140]}", txt.strip()
                    base = f"{it['title']}|{subj}|{it['at']:%Y%m%d}|{txt[:160]}"
                else:
                    head, body = it["title"], it["body"][:600] if official else it["body"][:240]
                    base = norm(head)
                    if not official:
                        nh = norm(head)
                        co = next((i for k, i in names if k in nh), None)
                key = hashlib.sha256(base.lower().encode()).hexdigest()
                if key in seen:
                    continue
                seen.add(key)
                c = classify(head, body, official, co.mcap if co else None)
                db.add(News(key=key, source=src, official=official, headline=head[:600], body=body, link=it["link"][:800], symbol=co.symbol if co else None, published_at=it["at"], **c))
                n += 1
            db.commit()
            msgs.append(f"{src}: {n} new")
        db.execute(delete(News).where(News.published_at < now - timedelta(days=200)))
        db.commit()
    if all("FAILED" in m for m in msgs):
        raise RuntimeError("; ".join(msgs))
    return "; ".join(msgs)
