import os

# config.py reads these at import time; set them before any bot.* import.
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-token")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ["OWNER_TELEGRAM_ID"] = "111"
# Deterministic regardless of the developer's .env (load_dotenv never overrides existing vars).
os.environ["LLM_PROVIDER"] = "claude"
os.environ["OPENAI_API_KEY"] = ""

from unittest.mock import AsyncMock, MagicMock  # noqa: E402

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from bot import database  # noqa: E402


@pytest_asyncio.fixture
async def db(tmp_path, monkeypatch):
    """Fresh SQLite DB; every module's `async_session` is pointed at it."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    for mod in ("bot.database", "bot.reminder_manager", "bot.mailcheck.service"):
        monkeypatch.setattr(f"{mod}.async_session", maker)
    yield maker
    await engine.dispose()


@pytest_asyncio.fixture
async def owner(db):
    async with db() as s:
        u = database.User(telegram_id=111, chat_id=999, first_name="Owner")
        s.add(u)
        await s.commit()
        return u


@pytest.fixture
def bot():
    b = MagicMock()
    b.send_message = AsyncMock()
    return b
