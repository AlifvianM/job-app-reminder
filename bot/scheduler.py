import logging
from datetime import timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from telegram import Bot

from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger

from bot.config import (
    DAILY_SUMMARY_HOUR, DAILY_SUMMARY_MINUTE, EMAIL_DAILY_HOUR, EMAIL_DAILY_MINUTE,
    EMAIL_POLL_MINUTES, OWNER_TELEGRAM_ID, USER_TIMEZONE,
)
from bot.mailcheck.service import check_inbox
from bot.database import User, async_session
from bot.handlers.reminders import build_daily_summary
from bot.reminder_manager import format_reminder_message, get_due_reminders, mark_reminder_sent

logger = logging.getLogger(__name__)


async def dispatch_due_reminders(bot: Bot) -> None:
    reminders = await get_due_reminders()
    for reminder in reminders:
        try:
            msg = format_reminder_message(reminder)
            await bot.send_message(chat_id=reminder.user.chat_id, text=msg)
            await mark_reminder_sent(reminder.id)
        except Exception as e:
            logger.error("Failed to send reminder %d: %s", reminder.id, e)


async def send_daily_summaries(bot: Bot) -> None:
    async with async_session() as session:
        result = await session.execute(select(User))
        users = result.scalars().all()

    for user in users:
        try:
            msg = await build_daily_summary(user)
            await bot.send_message(chat_id=user.chat_id, text=msg)
        except Exception as e:
            logger.error("Failed to send daily summary to user %d: %s", user.id, e)


def build_scheduler(bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")

    # Check for due reminders every minute
    scheduler.add_job(
        dispatch_due_reminders,
        trigger="interval",
        minutes=1,
        args=[bot],
        id="dispatch_reminders",
        replace_existing=True,
    )

    # Daily summary
    scheduler.add_job(
        send_daily_summaries,
        trigger=CronTrigger(
            hour=DAILY_SUMMARY_HOUR, minute=DAILY_SUMMARY_MINUTE, timezone=ZoneInfo(USER_TIMEZONE)
        ),
        args=[bot],
        id="daily_summary",
        replace_existing=True,
    )

    if OWNER_TELEGRAM_ID:
        # Daily check at local time (GMT+7 by default); always reports, even "no news".
        scheduler.add_job(
            check_inbox,
            trigger=CronTrigger(
                hour=EMAIL_DAILY_HOUR, minute=EMAIL_DAILY_MINUTE, timezone=ZoneInfo(USER_TIMEZONE)
            ),
            args=[bot],
            kwargs={"notify_empty": True, "scheduled": True},
            id="email_daily",
            replace_existing=True,
        )
        # Background polling; silent when nothing new.
        if EMAIL_POLL_MINUTES > 0:
            scheduler.add_job(
                check_inbox,
                trigger="interval",
                minutes=EMAIL_POLL_MINUTES,
                args=[bot],
                kwargs={"notify_empty": False, "scheduled": True},
                id="email_poll",
                replace_existing=True,
                max_instances=1,
            )

    return scheduler
