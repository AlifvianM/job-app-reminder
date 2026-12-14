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
POSTGRES_PASSWORD=choose_a_password
```

> Inside Docker the compose file builds `DATABASE_URL` itself from `POSTGRES_PASSWORD`; use letters and digits only in the password. For running on your computer set `DATABASE_URL=postgresql+asyncpg://hermes:<password>@localhost:5433/hermes`.

```bash
# 3. Build and start everything
docker-compose up --build
```

Both the `db` (PostgreSQL) and `bot` containers start. The bot initialises the database schema automatically on first run.

To run in the background:

```bash
docker-compose up --build -d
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
uv run python -m bot.doctor           # checks DB, owner, LLM config, IMAP login
uv run python -m bot.doctor --llm     # also tests the OpenAI key / Claude login with one tiny call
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
| `DAILY_SUMMARY_HOUR` | No | `9` | Hour (24h, in `USER_TIMEZONE`) at which the daily summary is sent |
| `DAILY_SUMMARY_MINUTE` | No | `0` | Minute at which the daily summary is sent |

---

## Email monitoring (optional)

Hermes reads your Gmail over **IMAP** (read-only, nothing is marked read) and asks an LLM to pick out replies to your applications: interview invites, assessments, offers, rejections, info requests, recruiter outreach. The model only receives the email text and returns JSON, with no tools, so a malicious email cannot make it act. Provider is **OpenAI** (API key, default when `OPENAI_API_KEY` is set) or **Claude** (headless `claude -p` on your subscription). Note that email text is sent to the chosen provider.

Setup:
1. **Gmail:** turn on 2-step verification, enable IMAP (Gmail settings → Forwarding and POP/IMAP), then create an **App Password** at <https://myaccount.google.com/apppasswords>.
2. **LLM key:** create an OpenAI API key at <https://platform.openai.com/api-keys> (API billing, separate from ChatGPT). Alternatively use Claude: `LLM_PROVIDER=claude`, run `claude setup-token` and set `CLAUDE_CODE_OAUTH_TOKEN` on servers.
3. **Variables:** set `OWNER_TELEGRAM_ID` (your numeric ID, ask @userinfobot; send `/start` to the bot once), `IMAP_USER`, `IMAP_PASSWORD`, `OPENAI_API_KEY`.
4. Check it: `uv run python -m bot.doctor --llm` (locally) or in the container terminal.

| Variable | Default | Description |
|---|---|---|
| `OWNER_TELEGRAM_ID` | — | Enables the feature; only this user can use it |
| `IMAP_USER` / `IMAP_PASSWORD` | — | Gmail address and App Password |
| `IMAP_HOST` | `imap.gmail.com` | IMAP server |
| `LLM_PROVIDER` | `openai` if key set, else `claude` | Which model classifies mail |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | — / `gpt-6.1-terra` | OpenAI key and model (list yours with `bot.doctor --models`) |
| `OPENAI_REASONING_EFFORT` | `low` | Sent to reasoning models only; `""` disables |
| `CLAUDE_CODE_OAUTH_TOKEN` | — | Only for `LLM_PROVIDER=claude` on servers (from `claude setup-token`) |
| `USER_TIMEZONE` | `Asia/Bangkok` | Timezone (GMT+7) for the daily email check and daily summary |
| `EMAIL_DAILY_HOUR` / `EMAIL_DAILY_MINUTE` | `10` / `0` | Daily check time in `USER_TIMEZONE` |
| `EMAIL_POLL_MINUTES` | `60` | Background check interval (`0` = off) |
| `EMAIL_CHECK_MODEL` | `haiku` | Model alias when `LLM_PROVIDER=claude` |
| `EMAIL_MAX_MESSAGES` / `EMAIL_BATCH_SIZE` | `150` / `25` | Newest N mails per check, classified N per `claude` call |
| `EMAIL_NOTIFY_ACKNOWLEDGEMENTS` | `false` | Also notify "we received your application" mails |
| `EMAIL_MIN_CONFIDENCE` | `0.6` | Drop classifier answers below this confidence |
| `EMAIL_NOTIFY_JOB_ALERTS` | `true` | Send job recommendations as one digest message |
| `EMAIL_BLOCKED_SENDERS` | — | Comma-separated sender substrings that are never job mail |
| `EMAIL_LINK_HOSTS` | LinkedIn, JobStreet, Glints, … | Hosts that get an "Open job" button |

Trigger a check any time:
- `/news` — mail since the last check
- `/news 30` or `/news 2 weeks` — look back that far (max 90 days); already-reported mail is shown again
- plain text such as "any replies from companies in the past 1 month?" works the same way

Each notification has a button to update the application's status. Promotions-category mail is skipped. Job recommendations ("you may be a good fit", job alerts) arrive as a single digest. Every notification has a **📧 Open in Gmail** button that opens that exact email. Job notifications also get **🔗 Open** buttons that jump straight to the LinkedIn (or other job site) page when the email contains a real job-page link: links are read from the email itself, tracking parameters are removed, and only allowlisted job sites with a job-looking URL get a button. Some senders (for example JobStreet alerts) hide every link behind opaque tracking redirects; for those only the Gmail button appears.

**Measuring quality.** `uv run python -m bot.evaluate` scores the classifier against labelled emails in `evals/mail_cases.json` and prints precision, recall and every mistake. Compare models with `uv run python -m bot.evaluate --models gpt-6.1-terra,gpt-6-luna,gpt-4.1` (it prints tokens used, so you can estimate cost); `uv run python -m bot.doctor --models` lists the models your key can use. When Hermes gets an email wrong, add it to that file and re-run before changing anything.

**Error alerts:** failures (wrong App Password, expired Claude token, IMAP unreachable, ...) are sent to you on Telegram with a hint. Scheduled failures repeat at most every 6 hours, and you get a "working again" message on recovery. Unhandled errors in any command are also sent to you.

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
| `/news [days]` | Check your inbox now for replies to applications, optionally looking back N days (owner only) |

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

Fires every day at `DAILY_SUMMARY_HOUR:DAILY_SUMMARY_MINUTE` in `USER_TIMEZONE` (default Asia/Bangkok, GMT+7). Sends every registered user:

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
├── docker-compose.yml       # Defines `db` (Postgres) and `bot` services (production-safe: no published ports)
├── docker-compose.override.yml  # Local dev only: publishes Postgres on 127.0.0.1:5433
├── Dockerfile               # Builds the bot image: python:3.12-slim + Claude Code CLI (only used when LLM_PROVIDER=claude) + deps via uv, non-root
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

---

## Deploying (Dokploy)

1. Create a **Compose** service from this repo (compose path `docker-compose.yml`). Do not use the override file on the server.
2. In the **Environment** tab set: `TELEGRAM_BOT_TOKEN`, `POSTGRES_PASSWORD` (letters/digits), `USER_TIMEZONE=Asia/Bangkok`. For email monitoring also `OWNER_TELEGRAM_ID`, `IMAP_USER`, `IMAP_PASSWORD`, `OPENAI_API_KEY` (or `LLM_PROVIDER=claude` + `CLAUDE_CODE_OAUTH_TOKEN`). Leave `OWNER_TELEGRAM_ID` unset until the rest is verified.
3. Stop any other copy of the bot (same token) before deploying: two pollers cause Telegram `Conflict` errors.
4. Deploy, check the logs for "Bot polling started", send `/start`.
5. Open the `bot` container terminal and run `python -m bot.doctor --llm`; then set `OWNER_TELEGRAM_ID`, redeploy, and send `/news 7`.
6. Back up the `pgdata` volume (e.g. a scheduled `pg_dump`). Existing local data can be moved with `pg_dump`/`psql`.
7. If the API key/token is invalid, expired or out of credit, you get a Telegram alert with the fix; update the variable and redeploy.
