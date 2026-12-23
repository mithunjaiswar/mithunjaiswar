"""Background automation on the NSE calendar. Every run is recorded so the health page can show the truth."""
import logging
import threading
import traceback
from datetime import timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import delete, select, update

from .config import IST
from .db import SessionLocal, utcnow
from .engines import patterns, scanner
from .market import amfi, extra, news, store
from .market.calendar import is_trading_day, now_ist, status
from .models import JobRun, PaperAccount, User
from .security import Ctx

log = logging.getLogger("trademind.jobs")
sched = BackgroundScheduler(timezone=IST)
_running: dict[str, threading.Lock] = {}
progress: dict[str, dict] = {}


def contexts(db, spaces=("real",)):
    for u in db.scalars(select(User)):
        for s in spaces:
            yield Ctx(db, u, None, s)


def run(name: str, fn, session_only=False) -> str:
    if session_only and not is_trading_day(now_ist().date()):
        return "skipped: market holiday"
    lock = _running.setdefault(name, threading.Lock())
    if not lock.acquire(blocking=False):
        return "already running"
    try:
        with SessionLocal() as db:
            jr = JobRun(name=name)
            db.add(jr)
            db.commit()
            jid = jr.id
        try:
            detail, st = str(fn() or "ok"), "ok"
        except Exception as e:  # noqa: BLE001 - recorded and shown on the health page
            log.error("job %s failed\n%s", name, traceback.format_exc())
            detail, st = f"{type(e).__name__}: {e}"[:900], "failed"
        with SessionLocal() as db:
            db.execute(update(JobRun).where(JobRun.id == jid).values(status=st, detail=detail, finished=utcnow()))
            db.commit()
        return f"{st}: {detail}"
    finally:
        progress.pop(name, None)
        lock.release()


def is_running(name):
    return name in _running and _running[name].locked()


def eod(days=None):
    """Prices -> snapshot -> pattern statistics -> paper trading -> alerts -> reports."""
    with SessionLocal() as db:
        before = store.last_date(db)
    msg = store.update_eod(lambda a, b, c: progress.__setitem__("eod", dict(done=a, total=b, day=c)), days)
    with SessionLocal() as db:
        after = store.last_date(db)
        fresh = after != before or not scanner.snapshots(db)
    for fn in (extra.bse_update, extra.fo_update):       # extra files: a failure here must not stop the main run
        try:
            msg += " | " + fn()
        except Exception as e:  # noqa: BLE001
            msg += f" | {fn.__name__} FAILED {type(e).__name__}"
    if fresh and after:
        progress["eod"] = dict(done=1, total=1, day="analysis")
        msg += " | " + scanner.snapshot_all()
        with SessionLocal() as db:
            store.kv_set(db, "pattern_stats", patterns.outcomes(store.panel(db)))
        msg += " | " + paper_run()
        user_jobs("close")
    return msg


def paper_run():
    from .engines import paper
    n = 0
    with SessionLocal() as db:
        for a in db.scalars(select(PaperAccount).where(PaperAccount.active)):
            n += paper.advance(db, a)
    return f"paper: {n} sessions"


def user_jobs(report=None):
    from . import reports, service
    from .engines import alerts
    n = 0
    with SessionLocal() as db:
        for c in contexts(db):
            n += alerts.evaluate(c)
            service.record_net_worth(c)
            if report:
                reports.build(c, report)
                alerts.notify(c, {"premarket": "Pre-market brief taiyar hai", "close": "Market close summary taiyar hai", "weekly": "Weekly review taiyar hai"}[report], link="/reports", dedupe=f"report-{report}-{now_ist().date()}")
    return f"{n} alerts"


def intraday():
    """Only useful with a live or delayed feed; with EOD data there is nothing new during the day."""
    from .market import live
    if not status()["open"]:
        return "market closed"
    with SessionLocal() as db:
        if all(live.feed_status(db, c.user.id)["kind"] == "eod" for c in contexts(db)):
            return "EOD data only: no intraday run"
    return user_jobs()


JOBS = {"eod": eod, "news": news.update, "results": extra.results_update, "ipo": extra.offers_update, "bse": extra.bse_update, "fo": extra.fo_update, "mf": amfi.update, "premarket": lambda: user_jobs("premarket"), "alerts": user_jobs, "weekly": lambda: user_jobs("weekly"), "intraday": intraday}


def start():
    with SessionLocal() as db:       # runs interrupted by a restart
        db.execute(update(JobRun).where(JobRun.status == "running").values(status="failed", detail="Interrupted by restart", finished=utcnow()))
        db.execute(delete(JobRun).where(JobRun.started < utcnow() - timedelta(days=30)))
        db.commit()
    add = lambda n, so=False, **kw: sched.add_job(run, "cron", args=[n, JOBS[n], so], id=f"{n}-{kw.get('hour')}", misfire_grace_time=1800, coalesce=True, **kw)  # noqa: E731
    add("premarket", True, day_of_week="mon-fri", hour=8, minute=30)
    add("intraday", True, day_of_week="mon-fri", hour="9-15", minute="*/5")
    for h, m in ((18, 45), (20, 15), (22, 30)):      # NSE publishes in the evening; later runs are no-ops when done
        add("eod", True, day_of_week="mon-fri", hour=h, minute=m)
    add("news", hour="7-23", minute="*/20")
    add("results", hour="8-23", minute="4-59/6")      # the feed lists only the newest 20 filings
    add("ipo", hour="9,14,20", minute=10)
    add("mf", hour=23, minute=15)
    add("weekly", day_of_week="sat", hour=10, minute=0)
    sched.start()
    with SessionLocal() as db:
        ld = store.last_date(db)
    if ld is None or ld < now_ist().date() - timedelta(days=1):       # first start, or the computer was off
        spawn("eod")
    spawn("news")
    spawn("ipo")
    spawn("results")


def spawn(name, *a):
    threading.Thread(target=run, args=(name, (lambda: JOBS[name](*a)) if a else JOBS[name]), daemon=True).start()
