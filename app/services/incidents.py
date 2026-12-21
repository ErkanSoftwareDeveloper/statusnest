from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.check_result import CheckResult
from app.models.incident import Incident
from app.models.monitor import Monitor


class MonitorURLChanged(Exception):
    """The check finished after the monitor was pointed elsewhere."""


def record_check(
    db: Session,
    monitor_id: int,
    checked_url: str,
    check_data: dict,
    *,
    user_id: int | None = None,
    require_active: bool = False,
) -> CheckResult | None:
    """Apply one observation inside the caller's transaction."""
    statement = select(Monitor.url).where(Monitor.id == monitor_id).with_for_update()
    if user_id is not None:
        statement = statement.where(Monitor.user_id == user_id)
    if require_active:
        statement = statement.where(Monitor.is_active.is_(True))

    current_url = db.scalar(statement)
    if current_url is None:
        return None
    # Compare paths exactly, even with a case-insensitive database collation.
    if current_url != checked_url:
        raise MonitorURLChanged

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    check_result = CheckResult(
        monitor_id=monitor_id,
        status_code=check_data["status_code"],
        response_time_ms=check_data["response_time_ms"],
        is_up=check_data["is_up"],
        checked_at=now,
    )
    db.add(check_result)

    open_incident = db.execute(
        select(Incident).where(
            Incident.monitor_id == monitor_id,
            Incident.resolved_at.is_(None),
        )
    ).scalar_one_or_none()

    if not check_result.is_up and open_incident is None:
        db.add(Incident(monitor_id=monitor_id, started_at=now))
    elif check_result.is_up and open_incident is not None:
        open_incident.resolved_at = now

    return check_result


async def save_check_and_incident(
    db: AsyncSession,
    monitor_id: int,
    check_data: dict,
    *,
    checked_url: str,
    user_id: int,
) -> CheckResult | None:
    check_result = await db.run_sync(
        record_check, monitor_id, checked_url, check_data, user_id=user_id
    )
    if check_result is None:
        return None

    await db.commit()
    await db.refresh(check_result)
    return check_result
