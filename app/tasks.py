import asyncio
import os
from functools import lru_cache

from celery.utils.log import get_task_logger
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.models.monitor import Monitor
from app.services.checker import check_url
from app.services.incidents import MonitorURLChanged, record_check
from app.worker import celery_app


logger = get_task_logger(__name__)


@lru_cache
def _engine(database_url: str):
    """One connection pool per worker process, created on first use."""
    return create_engine(database_url, pool_pre_ping=True)


@celery_app.task
def schedule_monitor_checks():
    with _engine(os.environ["DATABASE_SYNC_URL"]).connect() as connection:
        monitor_ids = connection.execute(
            text("SELECT id FROM monitors WHERE is_active = TRUE")
        ).scalars().all()

    for monitor_id in monitor_ids:
        check_monitor_task.delay(monitor_id)

    logger.info("Scheduled %s monitor checks", len(monitor_ids))

    return len(monitor_ids)


@celery_app.task
def check_monitor_task(monitor_id: int):
    _check_monitor(monitor_id)


def _check_monitor(monitor_id: int):
    WorkerSession = sessionmaker(
        bind=_engine(os.environ["DATABASE_SYNC_URL"]),
        expire_on_commit=False,
    )

    # Monitor
    with WorkerSession() as db:
        monitor = db.execute(
            select(Monitor).where(
                Monitor.id == monitor_id,
                Monitor.is_active.is_(True),
            )
        ).scalar_one_or_none()

        if monitor is None:
            return

        url = monitor.url

    # HTTP
    check_data = asyncio.run(check_url(url))

    try:
        with WorkerSession.begin() as db:
            record_check(db, monitor_id, url, check_data, require_active=True)
    except MonitorURLChanged:
        logger.info("Discarded check after URL change for monitor %s", monitor_id)
