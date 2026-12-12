"""Environment self-check: `uv run python -m bot.doctor [--gmail]`.

Catches wrong-environment problems (Docker vs host, missing CLI, DB unreachable) in seconds.
--gmail also makes one tiny read-only Gmail call (uses a little Pro quota).
"""
import asyncio
import os
import shutil
import subprocess
import sys

from sqlalchemy import text

from bot.config import CLAUDE_BIN, EMAIL_BACKEND, OWNER_TELEGRAM_ID, USER_TIMEZONE
from bot.database import engine, User, async_session

OK, BAD, WARN = "✅", "❌", "⚠️ "


async def check_db() -> tuple[str, str]:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return OK, f"database reachable ({engine.url.render_as_string(hide_password=True)})"
    except Exception as e:
        return BAD, f"database unreachable: {type(e).__name__}: {e}"


async def check_owner() -> tuple[str, str]:
    if not OWNER_TELEGRAM_ID:
        return WARN, "OWNER_TELEGRAM_ID not set: email monitoring is disabled"
    try:
        from sqlalchemy import select
        async with async_session() as s:
            u = (await s.execute(select(User).where(User.telegram_id == OWNER_TELEGRAM_ID))).scalar_one_or_none()
        if not u:
            return WARN, f"owner {OWNER_TELEGRAM_ID} has not sent /start to the bot yet"
        return OK, f"owner {OWNER_TELEGRAM_ID} registered"
    except Exception:
        return WARN, "owner check skipped (database unavailable)"


def check_claude() -> tuple[str, str]:
    path = shutil.which(CLAUDE_BIN)
    if not path:
        where = " (you are inside a container)" if os.path.exists("/.dockerenv") else ""
        return BAD, f"`{CLAUDE_BIN}` not found on PATH{where}; run on the host or set CLAUDE_BIN"
    out = subprocess.run([path, "--version"], capture_output=True, text=True).stdout.strip()
    return OK, f"claude CLI: {out} ({path})"


def check_gmail() -> tuple[str, str]:
    r = subprocess.run(
        [CLAUDE_BIN, "-p", "Call the Gmail list_labels tool once. Reply with only the word OK.",
         "--allowedTools", "mcp__claude_ai_Gmail__list_labels", "--max-turns", "3",
         "--model", "haiku", "--no-session-persistence"],
        capture_output=True, text=True, timeout=120, cwd="/tmp",
    )
    if r.returncode == 0 and "OK" in r.stdout:
        return OK, "Gmail connector answers (read-only)"
    return BAD, f"Gmail connector failed: {(r.stdout + r.stderr).strip()[:200]}"


async def main() -> int:
    results = [
        (OK, f"timezone {USER_TIMEZONE}, backend {EMAIL_BACKEND}"),
        await check_db(),
        await check_owner(),
        check_claude(),
    ]
    if "--gmail" in sys.argv and results[-1][0] == OK:
        results.append(check_gmail())
    elif "--gmail" not in sys.argv:
        results.append((WARN, "Gmail connector not tested (add --gmail)"))
    for icon, msg in results:
        print(f"{icon} {msg}")
    return 1 if any(i == BAD for i, _ in results) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
