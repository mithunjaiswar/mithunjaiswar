"""NSE capital-market trading calendar.

Source: NSE circulars NSE/CMTR/71775 (2026) and NSE/CMTR/78111 (2027, dated 22-Dec-2026).
Past years are not listed: for history, "a trading day" is a day for which NSE published prices.
"""
from datetime import date, datetime, time, timedelta

from ..config import IST

HOLIDAYS = {date.fromisoformat(k): v for k, v in {
    "2026-01-26": "Republic Day", "2026-03-03": "Holi", "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti", "2026-04-03": "Good Friday", "2026-04-14": "Dr. Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day", "2026-05-28": "Bakri Id", "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi", "2026-10-02": "Gandhi Jayanti", "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali-Balipratipada", "2026-11-24": "Guru Nanak Jayanti", "2026-12-25": "Christmas",
    "2027-01-26": "Republic Day", "2027-03-10": "Id-Ul-Fitr", "2027-03-22": "Holi", "2027-03-26": "Good Friday",
    "2027-04-14": "Dr. Ambedkar Jayanti", "2027-04-15": "Shri Ram Navami", "2027-04-19": "Shri Mahavir Jayanti",
    "2027-05-17": "Bakri Id", "2027-06-16": "Muharram", "2027-10-29": "Diwali Laxmi Pujan (Muhurat session only)",
}.items()}
COVERED = {2026, 2027}
PREOPEN, OPEN, CLOSE = time(9, 0), time(9, 15), time(15, 30)

# RBI press release 23-Mar-2026: MPC schedule for 2026-27 (decision day = last day).
MPC = [date(2026, 4, 8), date(2026, 6, 5), date(2026, 8, 5), date(2026, 10, 7), date(2026, 12, 4), date(2027, 2, 5)]


def now_ist() -> datetime:
    return datetime.now(IST)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in HOLIDAYS


def next_trading_day(d: date) -> date:
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def status(now: datetime | None = None) -> dict:
    now = now or now_ist()
    d, t = now.date(), now.time()
    nxt = d if is_trading_day(d) and t < OPEN else next_trading_day(d)
    base = {"now": now.isoformat(), "next_open": f"{nxt}T09:15:00+05:30", "calendar_verified": d.year in COVERED}
    if not is_trading_day(d):
        why = HOLIDAYS.get(d, "Weekend")
        return base | {"state": "holiday" if d in HOLIDAYS else "closed", "label": f"Closed - {why}", "open": False}
    if PREOPEN <= t < OPEN:
        return base | {"state": "preopen", "label": "Pre-open session", "open": False}
    if OPEN <= t < CLOSE:
        return base | {"state": "open", "label": "Market open", "open": True}
    return base | {"state": "closed", "label": "Market closed", "open": False}
