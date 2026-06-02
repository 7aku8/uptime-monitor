"""Harmonogramowanie checków przez APScheduler (jeden job per target)."""

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from psycopg_pool import AsyncConnectionPool

from app.alerter import Alerter
from app.checker import check_target
from app.repo import Target

logger = logging.getLogger(__name__)


def build_scheduler() -> AsyncIOScheduler:
    return AsyncIOScheduler()


def reload_jobs(
    scheduler: AsyncIOScheduler,
    targets: list[Target],
    pool: AsyncConnectionPool,
    alerter: Alerter,
) -> None:
    """Czyści wszystkie joby i tworzy po jednym na każdy enabled target."""
    scheduler.remove_all_jobs()
    # Pierwszy check krótko po starcie (rozłożony co 2s), bez czekania pełnego interwału.
    base = datetime.now(timezone.utc) + timedelta(seconds=2)
    for offset, target in enumerate(targets):
        scheduler.add_job(
            check_target,
            trigger=IntervalTrigger(seconds=target.check_interval_s),
            args=[target, pool, alerter],
            id=f"target-{target.id}",
            coalesce=True,
            max_instances=1,
            next_run_time=base + timedelta(seconds=offset * 2),
            replace_existing=True,
        )
    logger.info("Zaplanowano %d jobów", len(targets))
