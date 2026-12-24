from datetime import datetime, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import auth
from app.api.deps import get_current_user
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.check_result import CheckResult
from app.models.monitor import Monitor
from app.models.user import User


@pytest_asyncio.fixture
async def sessions(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'api.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_db():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    yield factory
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest_asyncio.fixture
async def client(sessions):
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def signed_in(sessions):
    async with sessions() as session:
        session.add(User(id=1, email="owner@example.com", password_hash="unused"))
        await session.commit()
    app.dependency_overrides[get_current_user] = lambda: User(id=1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"name": "n" * 101, "url": "https://example.com/"},
        {"name": "long url", "url": "https://example.com/" + "a" * 2040},
    ],
)
async def test_rejects_values_wider_than_their_columns(client, signed_in, payload):
    assert (await client.post("/monitors", json=payload)).status_code == 422


@pytest.mark.asyncio
async def test_update_rejects_a_long_name(client, signed_in):
    created = await client.post("/monitors", json={"name": "ok", "url": "https://example.com/"})
    response = await client.patch(f"/monitors/{created.json()['id']}", json={"name": "n" * 101})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_rejects_an_oversized_password(client):
    payload = {"email": "new@example.com", "password": "p" * 1025}
    assert (await client.post("/auth/register", json=payload)).status_code == 422


@pytest.mark.asyncio
async def test_concurrent_registration_returns_a_conflict(client, sessions, monkeypatch):
    real_hash = auth.hash_password

    def hash_after_rival_commits(password):
        # Runs between the duplicate lookup and the insert.
        import sqlite3

        path = sessions.kw["bind"].url.database
        with sqlite3.connect(path) as rival:
            rival.execute(
                "INSERT INTO users (email, password_hash) VALUES ('same@example.com', 'x')"
            )
        return real_hash(password)

    monkeypatch.setattr(auth, "hash_password", hash_after_rival_commits)
    payload = {"email": "same@example.com", "password": "correct horse"}
    assert (await client.post("/auth/register", json=payload)).status_code == 409


@pytest.mark.asyncio
async def test_check_history_is_paginated(client, sessions, signed_in):
    start = datetime(2026, 1, 1)
    async with sessions() as session:
        session.add(Monitor(id=1, user_id=1, name="m", url="https://example.com/"))
        session.add_all(
            CheckResult(
                monitor_id=1,
                status_code=200,
                response_time_ms=i,
                is_up=True,
                checked_at=start + timedelta(minutes=i),
            )
            for i in range(1005)
        )
        await session.commit()

    async def times(query=""):
        response = await client.get(f"/monitors/1/checks{query}")
        assert response.status_code == 200
        return [row["response_time_ms"] for row in response.json()]

    default = await times()
    assert len(default) == 1000 and default[0] == 1004
    assert await times("?limit=2&offset=1") == [1003, 1002]
    assert (await client.get("/monitors/1/checks?limit=1001")).status_code == 422
