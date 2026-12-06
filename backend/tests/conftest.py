import os
from pathlib import Path
from uuid import uuid4

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

sandbox = Path(__file__).resolve().parents[2] / ".runtime" / "tests"
sandbox.mkdir(parents=True, exist_ok=True)
database_file = sandbox / f"music-{uuid4().hex}.sqlite3"
os.environ.setdefault("MI_TEST_DATABASE_URL", "sqlite+aiosqlite:///" + database_file.as_posix())
os.environ["DATABASE_URL"] = os.environ["MI_TEST_DATABASE_URL"]
os.environ["REDIS_URL"] = ""
os.environ["APP_ENV"] = "development"
os.environ["APP_ORIGIN"] = "http://localhost:5173"
os.environ["JWT_SECRET"] = "pytest-only-not-a-production-secret"

from app.core.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def schema():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()
    database_file.unlink(missing_ok=True)


@pytest_asyncio.fixture
async def api():
    transport = ASGITransport(app=app, client=(f"test-{uuid4().hex}", 50000))
    async with AsyncClient(
        transport=transport, base_url="http://localhost:5173", headers={"X-Music-Client": "1"}
    ) as client:
        yield client
