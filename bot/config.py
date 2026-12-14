import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN: str = os.environ["TELEGRAM_BOT_TOKEN"]
DATABASE_URL: str = os.environ["DATABASE_URL"]

FOLLOWUP_REMINDER_DAYS: int = int(os.getenv("FOLLOWUP_REMINDER_DAYS", "7"))
INTERVIEW_PREP_HOURS: int = int(os.getenv("INTERVIEW_PREP_HOURS", "24"))
DEADLINE_ALERT_DAYS: int = int(os.getenv("DEADLINE_ALERT_DAYS", "2"))

DAILY_SUMMARY_HOUR: int = int(os.getenv("DAILY_SUMMARY_HOUR", "9"))
DAILY_SUMMARY_MINUTE: int = int(os.getenv("DAILY_SUMMARY_MINUTE", "0"))

# ── Email monitoring (see bot/mailcheck) ─────────────────────────────────────
# Only this Telegram user may trigger inbox checks or receive email notifications.
# Empty/0 disables the feature entirely.
OWNER_TELEGRAM_ID: int = int(os.getenv("OWNER_TELEGRAM_ID", "0") or 0)

# GMT+7 (Bangkok/Jakarta, no DST). Used for the daily email check and the daily summary crons.
USER_TIMEZONE: str = os.getenv("USER_TIMEZONE", "Asia/Bangkok")
EMAIL_DAILY_HOUR: int = int(os.getenv("EMAIL_DAILY_HOUR", "10"))
EMAIL_DAILY_MINUTE: int = int(os.getenv("EMAIL_DAILY_MINUTE", "0"))
# Minutes between background checks; 0 = only the daily check and /news.
EMAIL_POLL_MINUTES: int = int(os.getenv("EMAIL_POLL_MINUTES", "60"))
EMAIL_INITIAL_LOOKBACK_DAYS: int = int(os.getenv("EMAIL_INITIAL_LOOKBACK_DAYS", "3"))
# Replies with lower model confidence are dropped; job recommendations are sent as one digest.
EMAIL_MIN_CONFIDENCE: float = float(os.getenv("EMAIL_MIN_CONFIDENCE", "0.6"))
EMAIL_NOTIFY_JOB_ALERTS: bool = os.getenv("EMAIL_NOTIFY_JOB_ALERTS", "true").lower() == "true"
# Comma-separated substrings of the From header that are never job mail (e.g. "bca.co.id,tokopedia").
EMAIL_BLOCKED_SENDERS: list = [x.strip().lower() for x in os.getenv("EMAIL_BLOCKED_SENDERS", "").split(",") if x.strip()]
# "Open job" buttons are only built for links on these hosts (the email text is untrusted).
EMAIL_LINK_HOSTS: list = [x.strip().lower() for x in os.getenv(
    "EMAIL_LINK_HOSTS",
    "linkedin.com,jobstreet.com,jobstreet.co.id,glints.com,kalibrr.com,indeed.com,glassdoor.com,"
    "greenhouse.io,lever.co,workable.com,smartrecruiters.com,myworkdayjobs.com,applytojob.com,"
    "ashbyhq.com,recruitee.com,bamboohr.com,teamtailor.com,techinasia.com,dealls.com",
).split(",") if x.strip()]
EMAIL_NOTIFY_ACKNOWLEDGEMENTS: bool = os.getenv("EMAIL_NOTIFY_ACKNOWLEDGEMENTS", "false").lower() == "true"

# Mail is read over IMAP (Gmail: enable 2-step verification, then create an App Password).
IMAP_HOST: str = os.getenv("IMAP_HOST", "imap.gmail.com")
IMAP_USER: str = os.getenv("IMAP_USER", "")
# Google shows App Passwords as "xxxx xxxx xxxx xxxx"; the spaces are not part of the password.
IMAP_PASSWORD: str = os.getenv("IMAP_PASSWORD", "").replace(" ", "")
EMAIL_MAX_MESSAGES: int = int(os.getenv("EMAIL_MAX_MESSAGES", "150"))  # newest first
EMAIL_BATCH_SIZE: int = int(os.getenv("EMAIL_BATCH_SIZE", "25"))  # emails per `claude -p` call
# Which LLM classifies the mail: "openai" (API key) or "claude" (headless `claude -p`).
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-6.1-terra")
# Sent only to reasoning models (gpt-5 family, o-series); "" disables. Low keeps cost and latency down.
OPENAI_REASONING_EFFORT: str = os.getenv("OPENAI_REASONING_EFFORT", "low")
LLM_PROVIDER: str = os.getenv("LLM_PROVIDER") or ("openai" if OPENAI_API_KEY else "claude")
CLAUDE_BIN: str = os.getenv("CLAUDE_BIN", "claude")
EMAIL_CHECK_MODEL: str = os.getenv("EMAIL_CHECK_MODEL", "haiku")
EMAIL_CHECK_TIMEOUT_SECONDS: int = int(os.getenv("EMAIL_CHECK_TIMEOUT_SECONDS", "300"))
