"""
scheduler.py — Background post scheduler.
Uses APScheduler (tiny, CPU-only, no GPU, ~5MB).
"""
import logging
from datetime import datetime, timezone
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.cron import CronTrigger

log = logging.getLogger("pulse.scheduler")

_sched = BackgroundScheduler(timezone="UTC")
_sched.start()


def add_post(post_id, schedule_type, scheduled_at=None, cron_expr=None):
    from publishers import run_post
    remove_post(post_id)

    if schedule_type == "datetime" and scheduled_at:
        dt = datetime.fromisoformat(scheduled_at).replace(tzinfo=timezone.utc)
        if dt > datetime.now(timezone.utc):
            _sched.add_job(run_post, DateTrigger(run_date=dt),
                           args=[post_id], id=post_id, replace_existing=True)

    elif schedule_type == "recurring" and cron_expr:
        parts = cron_expr.strip().split()
        if len(parts) == 5:
            _sched.add_job(run_post, CronTrigger(
                minute=parts[0], hour=parts[1], day=parts[2],
                month=parts[3], day_of_week=parts[4]),
                args=[post_id], id=post_id, replace_existing=True)


def remove_post(post_id):
    try:
        _sched.remove_job(post_id)
    except Exception:
        pass


def run_queue():
    from publishers import run_post
    from database import get_db
    import threading
    db = get_db()
    rows = db.execute(
        "SELECT id FROM posts WHERE schedule_type='queue' AND status='pending' ORDER BY created_at"
    ).fetchall()
    db.close()
    for r in rows:
        threading.Thread(target=run_post, args=[r["id"]], daemon=True).start()
    return len(rows)


def restore():
    from database import get_db
    db = get_db()
    rows = db.execute(
        "SELECT id, schedule_type, scheduled_at, cron_expr FROM posts WHERE status='pending'"
    ).fetchall()
    db.close()
    n = 0
    for r in rows:
        add_post(r["id"], r["schedule_type"], r["scheduled_at"], r["cron_expr"])
        n += 1
    log.info(f"Restored {n} scheduled jobs")
    return n


def upcoming(limit=5):
    jobs = _sched.get_jobs()
    return [{"id": j.id,
             "next_run": j.next_run_time.isoformat() if j.next_run_time else None}
            for j in jobs[:limit]]
