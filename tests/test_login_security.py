import pytest
from pwdlib import PasswordHash

from app.api import auth
from app.models.user import User
from tests.test_api_limits import client, sessions  # noqa: F401


@pytest.fixture(autouse=True)
def fresh_limiter():
    auth.login_limiter.reset()


@pytest.mark.asyncio
async def test_repeated_failures_are_refused(client):
    payload = {"email": "nobody@example.com", "password": "wrong"}
    for _ in range(5):
        assert (await client.post("/auth/login", json=payload)).status_code == 401
    response = await client.post("/auth/login", json=payload)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


@pytest.mark.asyncio
async def test_existing_short_password_still_signs_in(client, sessions):
    async with sessions() as session:
        stored = PasswordHash.recommended().hash("old")
        session.add(User(email="old@example.com", password_hash=stored))
        await session.commit()
    response = await client.post(
        "/auth/login", json={"email": "old@example.com", "password": "old"}
    )
    assert response.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("password", ["short-pass1", "aaaaaaaaaaaaaaaa", "Newperson-2026!"])
async def test_weak_new_passwords_are_rejected(client, password):
    payload = {"email": "newperson@example.com", "password": password}
    assert (await client.post("/auth/register", json=payload)).status_code == 422
