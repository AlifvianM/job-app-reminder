import re
from typing import Optional

from sqlalchemy import select
from telegram import Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from bot.config import OWNER_TELEGRAM_ID
from bot.database import AppStatus, JobApplication, User, async_session
from bot.mailcheck.service import check_inbox
from bot.reminder_manager import schedule_reminders_for_application

_owner = filters.User(user_id=OWNER_TELEGRAM_ID) if OWNER_TELEGRAM_ID else filters.User(user_id=-1)


_UNITS = {"day": 1, "week": 7, "month": 30}
_RANGE = re.compile(r"(\d+|a|an|one|last|past)\s*(day|week|month)s?", re.I)


def parse_lookback(text: str) -> Optional[int]:
    """'30', '2 weeks', 'past month', 'last 7 days' -> days; None when no range is given."""
    text = text.strip()
    if text.isdigit():
        return max(1, min(int(text), 90))
    m = _RANGE.search(text)
    if not m:
        return None
    n = int(m.group(1)) if m.group(1).isdigit() else 1
    return max(1, min(n * _UNITS[m.group(2).lower()], 90))


async def news(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # /news -> since last check; /news 30 or "any replies in the past month?" -> history lookup
    text = " ".join(context.args) if context.args else (update.message.text or "")
    days = parse_lookback(text)
    scope = f"the past {days} days" if days else "new mail"
    await update.message.reply_text(f"🔎 Checking your inbox for {scope}, this can take a minute...")
    await check_inbox(context.bot, notify_empty=True, lookback_days=days)


async def email_status_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not OWNER_TELEGRAM_ID or update.effective_user.id != OWNER_TELEGRAM_ID:
        return
    if query.data == "emailstatus:dismiss":
        await query.edit_message_reply_markup(None)
        return

    _, app_id, status = query.data.split(":")
    async with async_session() as session:
        user = (await session.execute(
            select(User).where(User.telegram_id == update.effective_user.id)
        )).scalar_one()
        app = (await session.execute(
            select(JobApplication).where(JobApplication.id == int(app_id), JobApplication.user_id == user.id)
        )).scalar_one_or_none()
        if not app:
            await query.edit_message_reply_markup(None)
            return
        app.status = AppStatus(status)
        await session.commit()
        await session.refresh(app)
    await schedule_reminders_for_application(app.id, user)
    await query.edit_message_reply_markup(None)
    await query.message.reply_text(f"✅ #{app.id} {app.position} @ {app.company} → {status}")


# Registered AFTER the ConversationHandlers in the same group, so text typed during /add or
# /update goes to the conversation first and never triggers an inbox check.
email_command = CommandHandler("news", news, filters=_owner)
email_text = MessageHandler(
    _owner & filters.TEXT & ~filters.COMMAND
    & filters.Regex(re.compile(r"e-?mail|inbox|gmail|news|repl(y|ies)|response", re.I)),
    news,
)
email_callback = CallbackQueryHandler(email_status_callback, pattern=r"^emailstatus:")
