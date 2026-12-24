from app.core import rate_limit


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_limiter_blocks_then_recovers():
    clock = Clock()
    limiter = rate_limit.LoginLimiter(clock)
    for _ in range(rate_limit.MAX_PER_ACCOUNT):
        assert limiter.acquire("10.0.0.1", "Owner") == 0
    assert limiter.acquire("10.0.0.1", "owner") > 0
    # Another address is not locked out of the same account.
    assert limiter.acquire("10.0.0.2", "owner") == 0
    clock.now += rate_limit.WINDOW_SECONDS
    assert limiter.acquire("10.0.0.1", "owner") == 0


def test_limiter_caps_one_address_across_accounts():
    limiter = rate_limit.LoginLimiter()
    for i in range(rate_limit.MAX_PER_CLIENT):
        assert limiter.acquire("10.0.0.1", f"user{i}") == 0
    assert limiter.acquire("10.0.0.1", "one-more") > 0


def test_successful_sign_ins_are_not_counted():
    limiter = rate_limit.LoginLimiter()
    for _ in range(100):
        assert limiter.acquire("10.0.0.1", "owner") == 0
        limiter.succeeded("10.0.0.1", "owner")
