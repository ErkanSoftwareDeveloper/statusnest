from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.check_result import CheckResult
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.user import User
from app.schemas.check_result import CheckResultResponse
from app.schemas.monitor import MonitorCreate, MonitorResponse, MonitorUpdate
from app.services.checker import check_url
from app.services.incidents import MonitorURLChanged, save_check_and_incident

router = APIRouter(
    prefix="/monitors",
    tags=["monitors"],
)


@router.post(
    "",
    response_model=MonitorResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_monitor(
    data: MonitorCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    monitor = Monitor(
        user_id=current_user.id,
        name=data.name,
        url=str(data.url),
    )

    db.add(monitor)
    await db.commit()
    await db.refresh(monitor)

    return monitor


@router.get(
    "",
    response_model=list[MonitorResponse],
)
async def get_monitors(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Monitor).where(
            Monitor.user_id == current_user.id
        )
    )

    return result.scalars().all()


@router.get(
    "/{monitor_id}",
    response_model=MonitorResponse,
)
async def get_monitor(
    monitor_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Monitor).where(
            Monitor.id == monitor_id,
            Monitor.user_id == current_user.id,
        )
    )

    monitor = result.scalar_one_or_none()

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    return monitor


@router.patch(
    "/{monitor_id}",
    response_model=MonitorResponse,
)
async def update_monitor(
    monitor_id: int,
    data: MonitorUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Monitor).where(
            Monitor.id == monitor_id,
            Monitor.user_id == current_user.id,
        )
    )

    monitor = result.scalar_one_or_none()

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    if data.name is not None:
        monitor.name = data.name

    if data.url is not None:
        monitor.url = str(data.url)

    if data.is_active is not None:
        monitor.is_active = data.is_active

    await db.commit()
    await db.refresh(monitor)

    return monitor


@router.delete(
    "/{monitor_id}",
    status_code=204,
)
async def delete_monitor(
    monitor_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Monitor).where(
            Monitor.id == monitor_id,
            Monitor.user_id == current_user.id,
        ).with_for_update()
    )

    monitor = result.scalar_one_or_none()

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    # Use current reads after taking the same monitor lock as the check writer.
    for model in (CheckResult, Incident):
        history_id = await db.scalar(
            select(model.id)
            .where(model.monitor_id == monitor_id)
            .limit(1)
            .with_for_update()
        )
        if history_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Monitor has history. Disable it to stop scheduled checks.",
            )

    await db.delete(monitor)
    await db.commit()


@router.post("/{monitor_id}/check")
async def check_monitor(
    monitor_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Monitor).where(
            Monitor.id == monitor_id,
            Monitor.user_id == current_user.id,
        )
    )

    monitor = result.scalar_one_or_none()

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    url = monitor.url
    user_id = current_user.id

    await db.rollback()

    check_data = await check_url(url)

    try:
        check_result = await save_check_and_incident(
            db, monitor_id, check_data, checked_url=url, user_id=user_id
        )
    except MonitorURLChanged as exc:
        raise HTTPException(
            status_code=409,
            detail="Monitor URL changed during the check. Retry with the current URL.",
        ) from exc

    if check_result is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    return {
        "monitor_id": monitor_id,
        "status_code": check_result.status_code,
        "response_time_ms": check_result.response_time_ms,
        "is_up": check_result.is_up,
        "checked_at": check_result.checked_at,
    }


@router.get(
    "/{monitor_id}/checks",
    response_model=list[CheckResultResponse],
)
async def get_monitor_checks(
    monitor_id: int,
    limit: int = Query(1000, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Monitor).where(
            Monitor.id == monitor_id,
            Monitor.user_id == current_user.id,
        )
    )

    monitor = result.scalar_one_or_none()

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    result = await db.execute(
        select(CheckResult)
        .where(CheckResult.monitor_id == monitor.id)
        .order_by(CheckResult.checked_at.desc(), CheckResult.id.desc())
        .limit(limit)
        .offset(offset)
    )

    return result.scalars().all()


@router.get("/{monitor_id}/stats")
async def get_monitor_stats(
    monitor_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Monitor).where(
            Monitor.id == monitor_id,
            Monitor.user_id == current_user.id,
        )
    )

    monitor = result.scalar_one_or_none()

    if monitor is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    result = await db.execute(
        select(
            func.count(CheckResult.id),
            func.count(case((CheckResult.is_up.is_(True), 1))),
            func.avg(CheckResult.response_time_ms),
        ).where(
            CheckResult.monitor_id == monitor.id
        )
    )

    total_checks, successful_checks, average_response_time = result.one()

    uptime = (
        (successful_checks / total_checks) * 100
        if total_checks > 0
        else 0
    )

    return {
        "monitor_id": monitor.id,
        "total_checks": total_checks,
        "uptime": round(uptime, 2),
        "average_response_time_ms": (
            round(float(average_response_time), 2)
            if average_response_time is not None
            else 0
        ),
    }


@router.get("/{monitor_id}/incidents")
async def get_monitor_incidents(
    monitor_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    monitor_result = await db.execute(
        select(Monitor.id).where(
            Monitor.id == monitor_id,
            Monitor.user_id == current_user.id,
        )
    )

    monitor_exists = monitor_result.scalar_one_or_none()

    if monitor_exists is None:
        raise HTTPException(
            status_code=404,
            detail="Monitor not found",
        )

    result = await db.execute(
        select(Incident)
        .where(Incident.monitor_id == monitor_id)
        .order_by(Incident.started_at.desc())
    )

    incidents = result.scalars().all()

    return [
        {
            "id": incident.id,
            "monitor_id": incident.monitor_id,
            "started_at": incident.started_at,
            "resolved_at": incident.resolved_at,
        }
        for incident in incidents
    ]
