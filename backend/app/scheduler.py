from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import settings
from .ingest.service import daily_job

_scheduler = BackgroundScheduler(timezone=settings.timezone)


def start():
    _scheduler.add_job(
        daily_job, CronTrigger(hour=settings.ingest_hour, minute=0, timezone=settings.timezone),
        id="daily_ingest", replace_existing=True, misfire_grace_time=3600,
    )
    _scheduler.start()


def shutdown():
    _scheduler.shutdown(wait=False)

def next_run():
    job = _scheduler.get_job("daily_ingest")
    return job.next_run_time.isoformat() if job and job.next_run_time else None
