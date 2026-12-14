"""Environment self-check: `uv run python -m bot.doctor [--llm]`.

Catches wrong-environment problems (missing CLI, DB unreachable, bad IMAP login) in seconds.
--models lists the OpenAI models your key can use. --llm also makes one tiny call to the configured LLM provider to verify the key/login (costs a fraction of a cent).
"""
import asyncio
import os
import shutil
import subprocess
import sys

from sqlalchemy import text

from bot.config import CLAUDE_BIN, LLM_PROVIDER, OPENAI_API_KEY, OPENAI_MODEL, OWNER_TELEGRAM_ID, USER_TIMEZONE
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


def check_provider() -> tuple[str, str]:
    if LLM_PROVIDER == "openai":
        if not OPENAI_API_KEY:
            return BAD, "LLM_PROVIDER=openai but OPENAI_API_KEY is not set"
        return OK, f"LLM provider: openai ({OPENAI_MODEL}), key set"
    return check_claude()


async def check_openai_call() -> tuple[str, str]:
    from bot.mailcheck.errors import MailCheckError
    from bot.mailcheck.runner import openai_json
    try:
        r = await openai_json("Reply with ok=true.", "ping", {
            "type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
        })
        return (OK, "OpenAI answers") if r.get("ok") else (BAD, f"unexpected OpenAI reply: {r}")
    except MailCheckError as e:
        return BAD, str(e)


def check_claude() -> tuple[str, str]:
    path = shutil.which(CLAUDE_BIN)
    if not path:
        where = " (you are inside a container)" if os.path.exists("/.dockerenv") else ""
        return BAD, f"`{CLAUDE_BIN}` not found on PATH{where}; run on the host or set CLAUDE_BIN"
    out = subprocess.run([path, "--version"], capture_output=True, text=True).stdout.strip()
    return OK, f"claude CLI: {out} ({path})"


def check_imap() -> tuple[str, str]:
    from bot.mailcheck.errors import MailCheckError
    from bot.mailcheck.imap import check_login
    try:
        return OK, check_login()
    except MailCheckError as e:
        return BAD, str(e)
    except Exception as e:
        return BAD, f"IMAP unreachable: {type(e).__name__}: {e}"


def check_claude_login() -> tuple[str, str]:
    r = subprocess.run(
        [CLAUDE_BIN, "-p", "Reply with exactly: OK", "--tools", "", "--strict-mcp-config",
         "--model", "haiku", "--max-turns", "2", "--no-session-persistence"],
        capture_output=True, text=True, timeout=120, cwd="/tmp",
    )
    if r.returncode == 0 and "OK" in r.stdout:
        return OK, "claude can answer (login/token valid)"
    return BAD, f"claude call failed (login/token?): {(r.stdout + r.stderr).strip()[:200]}"


async def list_models() -> int:
    from bot.mailcheck.runner import _openai_client
    ids = sorted(m.id for m in (await _openai_client().models.list()).data)
    print("\n".join(i for i in ids if i.startswith(("gpt", "o1", "o3", "o4"))))
    return 0


async def main() -> int:
    if "--models" in sys.argv:
        return await list_models()
    results = [
        (OK, f"timezone {USER_TIMEZONE}"),
        await check_db(),
        await check_owner(),
        check_provider(),
    ]
    if OWNER_TELEGRAM_ID:
        results.append(check_imap())
    if "--llm" in sys.argv:
        if results[3][0] == OK:
            results.append(await check_openai_call() if LLM_PROVIDER == "openai" else check_claude_login())
    else:
        results.append((WARN, "LLM call not tested (add --llm)"))
    for icon, msg in results:
        print(f"{icon} {msg}")
    return 1 if any(i == BAD for i, _ in results) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
