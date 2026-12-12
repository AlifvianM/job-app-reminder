# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Hermes: a Telegram bot for tracking job applications and sending reminders. Python 3.12, python-telegram-bot 21.6 (polling), async SQLAlchemy 2.0 + asyncpg on PostgreSQL 16, APScheduler 3.x.

## Commands

```bash
# Everything in Docker (db + bot)
cp .env.example .env            # then set TELEGRAM_BOT_TOKEN and DATABASE_URL
docker-compose up --build       # needs POSTGRES_PASSWORD; no published ports (see override file)

# Local dev: bot on host, only Postgres in Docker
./setup.sh                      # copies .env.example, runs `uv sync` (creates .venv)
docker-compose up -d db        # docker-compose.override.yml publishes it on 127.0.0.1:5433
uv run python -m bot.main       # must be run as a module from repo root
```

Dependencies are managed with **uv**: they live in `pyproject.toml` with versions pinned in `uv.lock` (there is no `requirements.txt`). Use `uv add <pkg>` / `uv remove <pkg>` and commit both files; the Dockerfile installs with `uv sync --frozen --no-dev`, so the lockfile must be up to date or the image build fails. The project is an app, not a package (`package = false`), and Python 3.12 is pinned via `.python-version`.

- `DATABASE_URL` must use the async driver: `postgresql+asyncpg://...`. Use `localhost:5433` when running on the host (compose publishes Postgres on host port 5433, not 5432, to avoid clashing with a native Postgres); docker-compose overrides the bot container's `DATABASE_URL` to host `db`, so `.env` should keep the localhost form. The compose password comes from `POSTGRES_PASSWORD` (letters/digits only: it is interpolated into the container's `DATABASE_URL`); it only applies when the volume is first created.
- Tests: `uv run pytest -q` (single test: `uv run pytest tests/test_mailcheck_service.py::test_lookback_reshows_seen_mail_and_keeps_watermark`). They use a temporary SQLite file via the `db` fixture in `tests/conftest.py`, which repoints every module's `async_session`; if you add a module that imports `async_session`, add it to that fixture's module list. `run_claude` is always faked in tests, so no Claude quota is used.
- Environment self-check: `uv run python -m bot.doctor [--claude]` verifies DB, owner registration, the `claude` CLI, IMAP login, and (with `--claude`, uses a little quota) the Claude login/token. Run it first when something "does nothing".
- There is no linter or formatter configured. `config.py` reads required env vars at import time, so importing any `bot.*` module without `TELEGRAM_BOT_TOKEN` and `DATABASE_URL` set raises `KeyError`.

## Architecture

Entry point `bot/main.py` builds the PTB `Application`, registers handlers, and in `post_init` calls `init_db()` then starts an `AsyncIOScheduler` (stored in `bot_data["scheduler"]`) on the same event loop as the bot.

- **Schema management:** `init_db()` runs `Base.metadata.create_all`, which only creates missing tables; it never alters existing ones. `alembic` is a dependency, but `migrations/versions/` is empty and there is no `alembic.ini`/`env.py`, so column or enum changes to an existing database must be applied manually (or the volume reset).
- **No shared DB session:** every function opens its own `async with async_session()`. Models are in `bot/database.py` (`User` → `JobApplication` → `Reminder`; `expire_on_commit=False`, so detached objects stay readable).
- **Users are looked up by `telegram_id`** via a `_get_user` helper that is duplicated in `handlers/application.py` and `handlers/reminders.py`. Every command except `/start` replies "Please /start first." if the user is not registered.
- **Handlers** (`bot/handlers/`): `/add` and `/update` are `ConversationHandler`s. `/add` is a 7-state flow that stashes answers in `context.user_data` and saves on the last state. `/update` uses inline-keyboard callbacks (`status:<value>`) and only changes status. `/list`, `/delete`, `/reminders`, `/summary` are plain `CommandHandler`s. `/skip` and `/today` are registered as state-specific commands inside the conversation, reusing the same handler functions as the text input.
- **Reminder pipeline:**
  1. `reminder_manager.schedule_reminders_for_application(app_id, user)` deletes the app's unsent reminders and recreates FOLLOWUP / INTERVIEW_PREP / DEADLINE rows. It skips any whose fire time is already past. It is called after `/add` and after `/update` sets the status to INTERVIEW (only when an `interview_date` exists).
  2. `scheduler.dispatch_due_reminders` runs every minute, fetches rows with `scheduled_at <= now AND sent = false`, sends them to `user.chat_id`, and marks them sent. Failures are logged and the row stays unsent, so it is retried next minute.
  3. `scheduler.send_daily_summaries` is a cron job (`DAILY_SUMMARY_HOUR/MINUTE`, UTC) that messages every user. It calls `build_daily_summary` from `handlers/reminders.py` (so `scheduler` imports from `handlers`). DAILY_SUMMARY is never stored in `reminders`, even though the enum value exists.
- **Time handling:** all datetimes are naive and treated as UTC. "Now" is `datetime.now(timezone.utc).replace(tzinfo=None)`. User-entered interview times are stored as typed, with no timezone conversion. Follow-up and deadline times are computed from midnight of the date. `build_daily_summary` uses `date.today()` (host local date), which is not the same as the UTC basis elsewhere.

## Email monitoring (`bot/mailcheck/`, `bot/handlers/email.py`)

Optional, owner-only feature that reports replies to job applications via Telegram. Enabled only when `OWNER_TELEGRAM_ID` is set; that user must have sent `/start`.

- **Two stages:** `imap.py` reads Gmail over IMAP (`X-GM-RAW` search `after:<epoch> -from:me -category:promotions`, `BODY.PEEK` so nothing is marked read, newest `EMAIL_MAX_MESSAGES`, bodies cut to 2000 chars; Gmail needs an App Password). `runner.run_claude` then sends the mail in batches to a **tool-less** headless `claude -p` (`--tools ""`, `--strict-mcp-config`, prompt on stdin, `--json-schema`) from a temp cwd. Claude gets the text and returns JSON only; sender/subject/message id always come from the IMAP headers, never from the model, and invented ids are dropped. Keep Claude tool-less: emails are untrusted input.
- **Auth:** locally `claude` uses your logged-in session; in containers set `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`). The Dockerfile installs the pinned `@anthropic-ai/claude-code` and runs as a non-root user. Auth failures are recognised by keyword in `_explain_claude_failure` and produce a "run claude setup-token" hint.
- **Dedup key** is the SHA-1 of the `Message-ID` header, stored in `processed_emails.gmail_message_id` (String(64): never store raw Message-IDs).
- **Flow:** `service.check_inbox` loads the owner's applications into the prompt, dedupes against `processed_emails`, advances the `email_check_state` watermark only on success, then sends one plain-text Telegram message per email (no `parse_mode`, so email text can't inject markup). Matched interview/assessment/offer/rejection mails get a button (`emailstatus:<app_id>:<status>`) that sets the status and reschedules reminders. Acknowledgements are suppressed unless `EMAIL_NOTIFY_ACKNOWLEDGEMENTS=true`.
- **Error alerts:** any failure in `check_inbox` is sent to the owner. Scheduled runs (`scheduled=True`) repeat the same error at most every 6h (`_last_alert`) and announce recovery; `/news` always answers. `main.on_error` forwards unhandled handler exceptions to the owner.
- **Triggers:** cron `email_daily` at `EMAIL_DAILY_HOUR:MINUTE` in `USER_TIMEZONE` (always replies, even "no new replies"), interval `email_poll` every `EMAIL_POLL_MINUTES` (default 60, 0 disables; silent when empty), and `/news [N|"2 weeks"]` or any owner text matching email/inbox/news/reply/response. A lookback (`lookback_days`, parsed by `parse_lookback`, max 90) is a history query: it re-reports already-seen mail and neither records `processed_emails` nor moves the watermark. The text handler is registered after the ConversationHandlers in the same group so it cannot hijack `/add` answers; keep that order. `check_inbox` is serialized by a lock.
- **Timezone:** `USER_TIMEZONE` (default Asia/Bangkok) drives the email crons and the daily summary cron; compose also sets `TZ`. Reminder `scheduled_at` values remain naive UTC.
- **Cost:** each check is a few `claude -p` calls against the subscription quota, so keep the poll interval modest.

## Gotchas

- `delete_application` uses a bulk `delete(JobApplication)` statement, which bypasses the ORM `cascade="all, delete-orphan"` on `Reminder`. The `reminders.application_id` FK has no `ondelete`, so deleting an application that still has reminder rows may fail on a FK violation, even though the README says reminders are deleted with it. Verify before relying on this, and delete via the ORM instance or add `ondelete="CASCADE"` if you change it.
- The `Reminder` unique constraint `(application_id, reminder_type)` also covers sent rows. Rescheduling deletes only unsent ones, so re-scheduling after a reminder has been sent can hit the constraint.
- Changing `/update` or `/add` flows: the conversation state list in `application.py` is a single `range(9)` tuple shared by both conversations. Add new states at the end of it.
