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

# GMT+7 (Bangkok/Jakarta, no DST). Used for the daily email check cron.
USER_TIMEZONE: str = os.getenv("USER_TIMEZONE", "Asia/Bangkok")
EMAIL_DAILY_HOUR: int = int(os.getenv("EMAIL_DAILY_HOUR", "10"))
EMAIL_DAILY_MINUTE: int = int(os.getenv("EMAIL_DAILY_MINUTE", "0"))
# Minutes between background checks; 0 = only the daily check and /news.
EMAIL_POLL_MINUTES: int = int(os.getenv("EMAIL_POLL_MINUTES", "60"))
EMAIL_INITIAL_LOOKBACK_DAYS: int = int(os.getenv("EMAIL_INITIAL_LOOKBACK_DAYS", "3"))
EMAIL_NOTIFY_ACKNOWLEDGEMENTS: bool = os.getenv("EMAIL_NOTIFY_ACKNOWLEDGEMENTS", "false").lower() == "true"

# "gmail" = claude.ai Gmail connector, "chrome" = Claude in Chrome driving gmail.com
EMAIL_BACKEND: str = os.getenv("EMAIL_BACKEND", "gmail")
CLAUDE_BIN: str = os.getenv("CLAUDE_BIN", "claude")
EMAIL_CHECK_MODEL: str = os.getenv("EMAIL_CHECK_MODEL", "haiku")
EMAIL_CHECK_TIMEOUT_SECONDS: int = int(os.getenv("EMAIL_CHECK_TIMEOUT_SECONDS", "300"))
