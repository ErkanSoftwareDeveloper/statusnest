"""Locking behaviour that SQLite cannot show. Needs a migrated MySQL database."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.models.check_result import CheckResult
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.user import User
from app.services.incidents import record_check

URL = "https://example.com/"
WORKERS = 8

pytestmark = pytest.mark.skipif(
    "MYSQL_TEST_URL" not in os.environ, reason="MYSQL_TEST_URL is not set"
)


@pytest.fixture
def engine():
    engine = create_engine(os.environ["MYSQL_TEST_URL"], pool_size=WORKERS)
    yield engine
    engine.dispose()


@pytest.fixture
def monitor_id(engine):
    with Session(engine) as db, db.begin():
        user = User(email=f"{uuid.uuid4()}@example.com", password_hash="unused")
        db.add(user)
        db.flush()
        monitor = Monitor(user_id=user.id, name="concurrency", url=URL)
        db.add(monitor)
        db.flush()
        return monitor.id


def test_concurrent_failures_open_one_incident(engine, monitor_id):
    start = Barrier(WORKERS)

    def record_failure(_):
        start.wait()
        with Session(engine) as db, db.begin():
            record_check(
                db,
                monitor_id,
                URL,
                {"status_code": 503, "response_time_ms": 1, "is_up": False},
            )

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(record_failure, range(WORKERS)))

    with Session(engine) as db:
        for model, expected in ((CheckResult, WORKERS), (Incident, 1)):
            count = select(func.count()).select_from(model).where(model.monitor_id == monitor_id)
            assert db.scalar(count) == expected
