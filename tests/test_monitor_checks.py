from datetime import datetime
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import create_engine, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session

from app.api import monitors
from app.db.base import Base
from app.models.check_result import CheckResult
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.user import User

URL = "https://example.com/Health"


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "checks.db"
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setenv("DATABASE_SYNC_URL", str(engine.url))
    monkeypatch.setenv("CELERY_BROKER_URL", "memory://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db, db.begin():
            db.add(User(id=1, email="monitor@example.com", password_hash="unused"))
            db.flush()
            db.add(Monitor(id=1, name="Test", url=URL, user_id=1))
        yield engine
    finally:
        engine.dispose()


def change_monitor_during_check(engine, **changes):
    async def check(url):
        assert url == URL
        with engine.begin() as conn:
            conn.execute(update(Monitor).where(Monitor.id == 1).values(**changes))
        return {"status_code": 503, "is_up": False, "response_time_ms": 10}

    return check


def assert_no_observations(engine):
    with Session(engine) as db:
        assert db.scalar(select(CheckResult)) is None
        assert db.scalar(select(Incident)) is None


@pytest.mark.parametrize("changes", [{"url": URL.lower()}, {"is_active": False}])
def test_worker_discards_outdated_result(database, monkeypatch, changes):
    from app import tasks

    check = change_monitor_during_check(database, **changes)
    monkeypatch.setattr(tasks, "check_url", check)
    tasks.check_monitor_task(1)
    with Session(database) as db:
        monitor = db.get(Monitor, 1)
        for field, value in changes.items():
            assert getattr(monitor, field) == value
    assert_no_observations(database)


@pytest.mark.asyncio
async def test_manual_check_reports_conflict_on_url_change(database, api_session, monkeypatch):
    check = change_monitor_during_check(database, url=URL.lower())
    monkeypatch.setattr(monitors, "check_url", check)
    with pytest.raises(HTTPException) as error:
        await monitors.check_monitor(1, SimpleNamespace(id=1), api_session)
    assert error.value.status_code == 409
    assert_no_observations(database)


def test_worker_groups_failures_then_closes_incident(database, monkeypatch):
    from app import tasks

    statuses = iter([503, 503, 200])

    async def check(url):
        assert url == URL
        code = next(statuses)
        return {"status_code": code, "is_up": code == 200, "response_time_ms": 10}

    monkeypatch.setattr(tasks, "check_url", check)
    for _ in range(3):
        tasks.check_monitor_task(1)

    with Session(database) as db:
        incident = db.scalars(select(Incident)).one()
        checks = db.scalars(select(CheckResult).order_by(CheckResult.id)).all()
        assert [row.status_code for row in checks] == [503, 503, 200]
        assert incident.started_at == checks[0].checked_at
        assert incident.resolved_at == checks[2].checked_at


@pytest_asyncio.fixture
async def api_session(database):
    engine = create_async_engine(database.url.set(drivername="sqlite+aiosqlite"))
    try:
        async with AsyncSession(engine) as session:
            yield session
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_stats_count_each_success(api_session):
    user = SimpleNamespace(id=1)
    empty = await monitors.get_monitor_stats(1, user, api_session)
    assert empty["total_checks"] == empty["uptime"] == 0

    for code in (200, 503, 204):
        api_session.add(
            CheckResult(
                monitor_id=1,
                status_code=code,
                is_up=code < 400,
                response_time_ms=12,
            )
        )
    await api_session.commit()

    stats = await monitors.get_monitor_stats(1, user, api_session)
    assert stats["total_checks"] == 3
    assert stats["uptime"] == 66.67
    assert stats["average_response_time_ms"] == 12


@pytest.mark.asyncio
@pytest.mark.parametrize("with_incident", [False, True])
async def test_delete_preserves_monitor_history(api_session, with_incident):
    if with_incident:
        row = Incident(monitor_id=1, started_at=datetime(2026, 1, 1))
    else:
        row = CheckResult(monitor_id=1, is_up=True, status_code=200, response_time_ms=12)
    api_session.add(row)
    await api_session.commit()

    with pytest.raises(HTTPException) as error:
        await monitors.delete_monitor(1, SimpleNamespace(id=1), api_session)
    assert error.value.status_code == 409
    assert await api_session.scalar(select(Monitor.id)) == 1
    assert await api_session.scalar(select(type(row).monitor_id)) == 1


@pytest.mark.asyncio
async def test_only_owner_can_delete_unused_monitor(api_session):
    with pytest.raises(HTTPException) as error:
        await monitors.delete_monitor(1, SimpleNamespace(id=2), api_session)
    assert error.value.status_code == 404

    await monitors.delete_monitor(1, SimpleNamespace(id=1), api_session)
    assert await api_session.scalar(select(Monitor.id)) is None


def test_worker_reuses_one_engine(database, monkeypatch):
    from app import tasks

    created = []

    def counting_create_engine(*args, **kwargs):
        created.append(args)
        return create_engine(*args, **kwargs)

    async def check(url):
        return {"status_code": 200, "is_up": True, "response_time_ms": 1}

    monkeypatch.setattr(tasks, "create_engine", counting_create_engine)
    monkeypatch.setattr(tasks, "check_url", check)
    for _ in range(3):
        tasks.check_monitor_task(1)

    assert len(created) == 1
