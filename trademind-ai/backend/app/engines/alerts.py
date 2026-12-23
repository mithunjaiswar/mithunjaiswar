"""Alert rules and notification delivery. In-app is always on; email/Telegram/push only after the user configures AND enables them."""
import logging
import os
import smtplib
from datetime import timedelta
from email.message import EmailMessage

import httpx
from sqlalchemy import select

from ..market import live, store
from ..market.calendar import now_ist
from ..models import Alert, CorpAction, MarketEvent, News, Notification, PaperAccount
from . import scanner

log = logging.getLogger("trademind.alerts")
KINDS = {  # kind: (label, needs symbol, needs threshold, unit)
    "price_above": ("Price above", True, True, "₹"), "price_below": ("Price below", True, True, "₹"), "support_break": ("Support breakdown", True, False, ""), "resistance_break": ("Resistance breakout", True, False, ""),
    "volume": ("Unusual volume", True, True, "x average"), "news": ("Important company news", True, False, ""), "earnings": ("Earnings / board meeting", True, False, ""), "dividend": ("Dividend announcement", True, False, ""),
    "volatility": ("High volatility (day move)", True, True, "%"), "portfolio_loss": ("Portfolio day loss", False, True, "%"), "concentration": ("Excessive concentration", False, True, "% in one stock"),
    "data_failure": ("Data connection failure", False, False, ""), "paper_limit": ("Paper trading risk limit", False, False, "")}


def notify(ctx, title, body="", level="info", link="", dedupe=None) -> bool:
    """Create one notification; the same dedupe key never notifies twice."""
    key = (dedupe or f"{title}|{now_ist().date()}")[:120]
    if ctx.db.scalar(ctx.q(Notification).where(Notification.dedupe == key)):
        return False
    ctx.add(Notification, title=title[:200], body=body, level=level, link=link, dedupe=key)
    if ctx.space == "real":
        deliver(ctx.setting("channels"), title, body, ctx, link)
    return True


def deliver(ch: dict, title, body, ctx=None, link=""):
    out = {}
    if ctx is not None:
        from .. import push
        if sent := push.send(ctx.db, ctx.user.id, title, body, link):      # only browsers the user switched on
            out["push"] = sent
    if ch.get("email_on") and ch.get("email") and os.getenv("SMTP_HOST"):
        try:
            m = EmailMessage()
            m["Subject"], m["From"], m["To"] = f"[TradeMind] {title}", os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "")), ch["email"]
            m.set_content(body or title)
            with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=15) as s:
                s.starttls()
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                s.send_message(m)
            out["email"] = "sent"
        except Exception as e:  # noqa: BLE001 - delivery must not break the alert run
            log.warning("email failed: %s", type(e).__name__)
            out["email"] = f"failed: {type(e).__name__}"
    if ch.get("telegram_on") and ch.get("telegram_chat") and os.getenv("TELEGRAM_BOT_TOKEN"):
        try:
            httpx.post(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage", json=dict(chat_id=ch["telegram_chat"], text=f"{title}\n{body}"), timeout=15).raise_for_status()
            out["telegram"] = "sent"
        except Exception as e:  # noqa: BLE001 - never log the URL: it contains the token
            log.warning("telegram failed: %s", type(e).__name__)
            out["telegram"] = f"failed: {type(e).__name__}"
    return out


def check(a: Alert, q: dict | None, d: dict | None, extra: dict) -> tuple[str, str] | None:
    """(dedupe key, message) when the rule fires."""
    day, th = (q or {}).get("as_of", "")[:10], a.threshold
    if a.kind in ("price_above", "price_below", "volatility") and (not q or q["stale"]):
        return None                     # no decision on stale prices
    if a.kind == "price_above" and q["price"] >= th:
        return f"above-{th}", f"{a.symbol} ₹{q['price']} hai, aapke level ₹{th} ke upar ({q['source']})."
    if a.kind == "price_below" and q["price"] <= th:
        return f"below-{th}", f"{a.symbol} ₹{q['price']} hai, aapke level ₹{th} ke neeche ({q['source']})."
    if a.kind == "volatility" and q["pct"] is not None and abs(q["pct"]) >= th:
        return day, f"{a.symbol} aaj {q['pct']:+.2f}% hila."
    if a.kind == "volume" and d and (d["vol_ratio"] or 0) >= th:
        return str(extra["snap_date"]), f"{a.symbol} ka volume average ka {d['vol_ratio']} guna."
    if a.kind in ("support_break", "resistance_break") and d:
        k = "breakdown" if a.kind == "support_break" else "breakout"
        if e := next((e for e in d["events"] if e["kind"] == k), None):
            return str(extra["snap_date"]), f"{a.symbol}: {e['text']}"
    if a.kind == "news" and (n := extra["news"].get(a.symbol)):
        return f"n{n.id}", n.headline
    if a.kind == "earnings" and (e := extra["board"].get(a.symbol)):
        return f"{e.date}", f"{a.symbol} board meeting {e.date}: {e.title[:160]}"
    if a.kind == "dividend" and (c := extra["div"].get(a.symbol)):
        return f"{c.ex_date}", f"{a.symbol} ex-date {c.ex_date}: {c.purpose}"
    if a.kind == "portfolio_loss" and extra.get("day_pct") is not None and extra["day_pct"] <= -abs(th):
        return extra["day"], f"Portfolio {extra['day_pct']:.2f}% gira (limit {th}%)."
    if a.kind == "concentration" and extra.get("top") and extra["top"][1] >= th:
        return f"{extra['top'][0]}-{int(extra['top'][1] // 5)}", f"{extra['top'][0]} portfolio ka {extra['top'][1]:.0f}% hai (limit {th}%)."
    if a.kind == "data_failure" and extra["feed"]["eod_stale"]:
        return extra["feed"]["expected_eod"], f"Market data purana hai: aakhri data {extra['feed']['last_eod']}, hona chahiye {extra['feed']['expected_eod']}."
    if a.kind == "paper_limit" and (p := extra["paper"]):
        return p[0], p[1]
    return None


def evaluate(ctx) -> int:
    al = [a for a in ctx.all(Alert) if a.active]
    if not al:
        return 0
    from .. import service
    db, syms = ctx.db, {a.symbol for a in al if a.symbol}
    now = now_ist().replace(tzinfo=None)
    snaps = scanner.snapshots(db)
    x = dict(feed=live.feed_status(db, ctx.user.id), snap_date=next(iter(snaps.values()))[0] if snaps else None, news={}, board={}, div={}, paper=None)
    for n in db.scalars(select(News).where(News.symbol.in_(syms), News.importance >= 2, News.published_at > now - timedelta(days=2)).order_by(News.published_at)):
        x["news"][n.symbol] = n
    for e in db.scalars(select(MarketEvent).where(MarketEvent.symbol.in_(syms), MarketEvent.kind == "board", MarketEvent.date >= now.date(), MarketEvent.date <= now.date() + timedelta(days=3)).order_by(MarketEvent.date.desc())):
        x["board"][e.symbol] = e
    for c in store.dividends(db, CorpAction.symbol.in_(syms), CorpAction.ex_date >= now.date()):
        x["div"][c.symbol] = c
    if any(a.kind in ("portfolio_loss", "concentration") for a in al):
        o = service.portfolio(ctx)
        x["day"], x["day_pct"] = o["as_of"], o["totals"]["day_pct"]
        h = max(o["holdings"], key=lambda h: h["weight"] or 0, default=None)
        x["top"] = (h["symbol"], h["weight"]) if h else None
    if any(a.kind == "paper_limit" for a in al):
        for p in ctx.all(PaperAccount):
            if (p.state or {}).get("cooldown_reason"):
                x["paper"] = (f"{p.id}-{p.state['cooldown_until']}", f"{p.name}: {p.state['cooldown_reason']}")
    qs, n = live.quotes(db, sorted(syms), ctx.user.id), 0
    for a in al:
        hit = check(a, qs.get(a.symbol), snaps.get(a.symbol, (None, None))[1], x)
        if not hit:
            if a.kind in ("price_above", "price_below") and a.last_key and qs.get(a.symbol):
                a.last_key = ""         # re-arm once price moves back
            continue
        if hit[0] == a.last_key:
            continue
        a.last_key = hit[0][:80]
        db.commit()
        stamp = f"-{now_ist():%Y%m%d}" if a.kind.startswith("price") else ""
        n += notify(ctx, KINDS[a.kind][0] + (f": {a.symbol}" if a.symbol else ""), hit[1], "warning", f"/stock/{a.symbol}" if a.symbol else "/alerts", f"alert-{a.id}-{hit[0]}{stamp}")
    db.commit()
    return n
