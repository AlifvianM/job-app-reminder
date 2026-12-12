# Hermes

A Telegram bot that helps you track job applications and stay on top of your job search. Log applications, update statuses, and receive automated reminders — all from your Telegram chat.

**Tech stack:** Python 3.12 · python-telegram-bot 21.6 · SQLAlchemy 2.0 · PostgreSQL 16 · APScheduler · Docker Compose

---

## Features

- **Log applications** via a guided conversation (`/add`)
- **Track status** — Applied, Interview, Offer, Rejected, Ghosted, Withdrawn
- **Automated reminders:**
  - Follow-up nudge after N days of no response
  - Interview prep alert N hours before your interview
  - Deadline alert N days before an application closes
  - Daily summary sent every morning
- **On-demand commands** to list, update, delete, and view reminders

---

## Prerequisites

- **[uv](https://docs.astral.sh/uv/)** (for local dev; manages Python 3.12 and the virtualenv)
- **Docker & Docker Compose** (for the containerised path)
- **A Telegram bot token** — create one via [@BotFather](https://t.me/BotFather)

### Docker Desktop alternative — OrbStack (recommended)

Docker Desktop can be heavy on RAM. On macOS, **OrbStack** is a drop-in replacement that uses a fraction of the memory:

1. Download from [orbstack.dev](https://orbstack.dev)
2. Install and launch — it exposes the same Docker socket, so `docker` and `docker-compose` commands work identically
3. No other changes needed

---

## Quickstart (Docker — recommended)

```bash
# 1. Clone the repo
git clone <repo-url>
cd hermes

# 2. Create your .env file
cp .env.example .env
```

Open `.env` and fill in at minimum:

```env
TELEGRAM_BOT_TOKEN=your_bot_token_here
DATABASE_URL=postgresql+asyncpg://hermes:hermes_pass@db:5432/hermes
```

> The `DATABASE_URL` above matches the credentials already set in `docker-compose.yml`. Only change it if you customise the Postgres service.

```bash
# 3. Build and start everything (the bot service is behind the "container" profile)
docker-compose --profile container up --build
```

Both the `db` (PostgreSQL) and `bot` containers start. The bot initialises the database schema automatically on first run.

To run in the background:

```bash
docker-compose --profile container up --build -d
```

To stop:

```bash
docker-compose down
```

---

## Local Development Setup

Use this path if you want to run the bot outside Docker (e.g. for debugging or hot-reloading).

```bash
# 1. Run the setup script — runs `uv sync` to create .venv and install dependencies
./setup.sh
```

```bash
# 2. Edit .env
#    Set TELEGRAM_BOT_TOKEN and point DATABASE_URL at localhost
#    Example:
#    DATABASE_URL=postgresql+asyncpg://hermes:hermes_pass@localhost:5433/hermes
```

```bash
# 3. Start only the database container
docker-compose up -d db
```

```bash
# 4. Run the bot (uv uses the project's .venv automatically)
uv run python -m bot.main
```

To add or update dependencies, use `uv add <package>` / `uv lock --upgrade-package <package>` and commit both `pyproject.toml` and `uv.lock`.

The bot calls `init_db()` on startup, which creates all tables via SQLAlchemy's `create_all` — no separate migration step needed for a fresh database.

---

## Development

```bash
uv run pytest -q                      # tests (temporary SQLite DB; no Claude quota used)
uv run python -m bot.doctor           # checks DB, owner, claude CLI
uv run python -m bot.doctor --gmail   # also tests the Gmail connector (uses a little quota)
```

---

## Environment Variables

All variables are loaded from `.env` (see `.env.example`).

| Variable | Required | Default | Description |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Yes | — | Bot token from @BotFather |
| `DATABASE_URL` | Yes | — | Async PostgreSQL DSN (`postgresql+asyncpg://...`) |
| `FOLLOWUP_REMINDER_DAYS` | No | `7` | Days after applying before a follow-up reminder is sent |
| `INTERVIEW_PREP_HOURS` | No | `24` | Hours before an interview to send the prep reminder |
| `DEADLINE_ALERT_DAYS` | No | `2` | Days before a deadline to send the deadline alert |
| `DAILY_SUMMARY_HOUR` | No | `9` | Hour (UTC, 24h) at which the daily summary is sent |
| `DAILY_SUMMARY_MINUTE` | No | `0` | Minute at which the daily summary is sent |

---

## Email monitoring (optional)

Hermes can watch your Gmail for replies to your applications (interview invites, assessments, offers, rejections, info requests, recruiter outreach) and notify you on Telegram. It uses a headless Claude Code session (`claude -p`) with your Claude Pro login, so no API key is needed.

Requirements:
- The [Claude Code CLI](https://claude.com/claude-code) installed and logged in on the machine running the bot, with the **Gmail connector** enabled on your claude.ai account (Settings → Connectors). To use Claude in Chrome instead, set `EMAIL_BACKEND=chrome` (Chrome must be open and signed in to Gmail; untested).
- Run the bot **on the host** (`docker-compose up -d db`, then `uv run python -m bot.main`), not in the Docker container: the container has no `claude` CLI, and checks fail with "CLI not found".
- In `.env`, set `OWNER_TELEGRAM_ID` to your numeric Telegram ID (ask @userinfobot) and send `/start` to the bot once.

| Variable | Default | Description |
|---|---|---|
| `OWNER_TELEGRAM_ID` | — | Enables the feature; only this user can use it |
| `USER_TIMEZONE` | `Asia/Bangkok` | Timezone for the daily check (GMT+7) |
| `EMAIL_DAILY_HOUR` / `EMAIL_DAILY_MINUTE` | `10` / `0` | Daily check time in `USER_TIMEZONE` |
| `EMAIL_POLL_MINUTES` | `60` | Background check interval (`0` = off) |
| `EMAIL_BACKEND` | `gmail` | `gmail` (connector) or `chrome` |
| `EMAIL_CHECK_MODEL` | `haiku` | Model used for the check |
| `EMAIL_NOTIFY_ACKNOWLEDGEMENTS` | `false` | Also notify "we received your application" mails |

Trigger a check any time:
- `/news` — mail since the last check
- `/news 30` or `/news 2 weeks` — look back that far (max 90 days); already-reported mail is shown again
- plain text such as "any replies from companies in the past 1 month?" works the same way Each notification has a button to update the application's status. Each check uses your Claude Pro quota.

---

## Bot Commands

| Command | Description |
|---|---|
| `/start` | Register your account and display the welcome message |
| `/help` | Show the command reference |
| `/add` | Start a guided conversation to log a new job application |
| `/list` | List all your applications with status and key dates |
| `/update <id>` | Update the status of an application via inline buttons |
| `/delete <id>` | Permanently delete an application and its reminders |
| `/reminders` | Show all pending (unsent) reminders |
| `/summary` | Trigger the daily summary on demand |
| `/news [days]` | Check your inbox now for replies to applications, optionally looking back N days (owner only, see Email monitoring) |

### `/add` conversation flow

```
Company name?
  → Position / role title?
    → Date applied (YYYY-MM-DD or /today)
      → Deadline (YYYY-MM-DD or /skip)
        → Interview date/time (YYYY-MM-DD HH:MM or /skip)
          → Job posting URL (or /skip)
            → Notes (or /skip)
```

Send `/cancel` at any step to abort.

---

## Automated Reminders

The scheduler (`APScheduler`) runs two background jobs:

### 1. Due reminder dispatcher (every minute)

Checks the `reminders` table for any row where `scheduled_at <= now` and `sent = false`, sends the message to the user's Telegram chat, then marks it as sent.

Three reminder types are scheduled when an application is added (or updated to Interview status):

| Type | When it fires | Condition |
|---|---|---|
| **Follow-up** | `applied_date + FOLLOWUP_REMINDER_DAYS` | Only if status is still `applied` |
| **Interview prep** | `interview_date - INTERVIEW_PREP_HOURS` | Only if `interview_date` is set and in the future |
| **Deadline alert** | `deadline - DEADLINE_ALERT_DAYS` | Only if `deadline` is set and alert time is in the future |

Existing unsent reminders for an application are cleared and rescheduled whenever `/update` is used.

### 2. Daily summary (cron)

Fires every day at `DAILY_SUMMARY_HOUR:DAILY_SUMMARY_MINUTE` UTC. Sends every registered user:

- Total application count
- Breakdown by status
- Upcoming interviews (from today onwards)
- Deadlines falling within the next 7 days

---

## Database Schema

Three tables managed by SQLAlchemy ORM (`bot/database.py`):

### `users`

| Column | Type | Notes |
|---|---|---|
| `id` | integer PK | Auto-increment |
| `telegram_id` | bigint | Unique; the Telegram user ID |
| `chat_id` | bigint | The chat to send messages to |
| `username` | varchar(64) | Optional |
| `first_name` | varchar(64) | Optional |
| `created_at` | timestamp | Server default |

### `job_applications`

| Column | Type | Notes |
|---|---|---|
| `id` | integer PK | Auto-increment |
| `user_id` | integer FK → users | Cascade delete |
| `company` | varchar(128) | |
| `position` | varchar(128) | |
| `applied_date` | date | |
| `status` | enum | `applied` · `interview` · `offer` · `rejected` · `ghosted` · `withdrawn` |
| `interview_date` | timestamp | Optional |
| `deadline` | date | Optional |
| `job_url` | varchar(512) | Optional |
| `notes` | text | Optional |
| `created_at` / `updated_at` | timestamp | Auto-managed |

### `reminders`

| Column | Type | Notes |
|---|---|---|
| `id` | integer PK | Auto-increment |
| `user_id` | integer FK → users | |
| `application_id` | integer FK → job_applications | Nullable (daily summary has no linked app) |
| `reminder_type` | enum | `followup` · `interview_prep` · `deadline` · `daily_summary` |
| `scheduled_at` | timestamp | When to fire |
| `sent` | boolean | Default false |
| `sent_at` | timestamp | Set when delivered |

Unique constraint on `(application_id, reminder_type)` prevents duplicate reminders per application.

---

## Project Structure

```
hermes/
├── bot/
│   ├── main.py              # Entry point — builds the Application, registers handlers, starts polling
│   ├── config.py            # Loads and exports all env variables
│   ├── database.py          # SQLAlchemy models (User, JobApplication, Reminder) and engine setup
│   ├── reminder_manager.py  # Schedules, queries, and formats reminders
│   ├── scheduler.py         # APScheduler jobs (due reminder dispatcher + daily summary cron + email checks)
│   ├── mailcheck/           # Email monitoring: claude -p runner + inbox check service
│   └── handlers/
│       ├── start.py         # /start and /help handlers
│       ├── application.py   # /add, /list, /update, /delete conversation handlers
│       └── reminders.py     # /reminders and /summary handlers
├── tests/                   # pytest suite
├── migrations/
│   └── versions/            # Alembic migration scripts (if used for schema changes)
├── .env.example             # Template for required environment variables
├── docker-compose.yml       # Defines `db` (Postgres) and `bot` services
├── Dockerfile               # Builds the bot image from python:3.12-slim, installs deps with uv
├── pyproject.toml           # Project metadata and dependencies (managed by uv)
├── uv.lock                  # Locked dependency versions
└── setup.sh                 # Local dev bootstrap script
```

---

## Common Issues

**Bot starts but commands do nothing**
- Make sure you sent `/start` first. The bot requires a registered user record before processing any other command.

**`KeyError: TELEGRAM_BOT_TOKEN`**
- Your `.env` file is missing or the variable is not set. Double-check `.env` exists in the project root.

**`asyncpg` connection refused**
- The database container may not be ready yet. Wait a few seconds and restart the bot container: `docker-compose restart bot`

**Reminders not arriving**
- Check that `scheduled_at` is stored without timezone info (naive UTC). The scheduler compares against `datetime.now(timezone.utc).replace(tzinfo=None)`.
