import os

os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test-secret-key-only-for-pytest",
)

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
