from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from bot.database import User, async_session


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tg_user = update.effective_user
    chat_id = update.effective_chat.id

    async with async_session() as session:
        result = await session.execute(select(User).where(User.telegram_id == tg_user.id))
        user = result.scalar_one_or_none()

        if not user:
            user = User(
                telegram_id=tg_user.id,
                chat_id=chat_id,
                username=tg_user.username,
                first_name=tg_user.first_name,
            )
            session.add(user)
            await session.commit()
            greeting = f"Welcome to Hermes, {tg_user.first_name}! I'll keep your job search on track."
        else:
            greeting = f"Welcome back, {tg_user.first_name}!"

    await update.message.reply_text(
        f"{greeting}\n\n"
        "Commands:\n"
        "  /add — add a new job application\n"
        "  /list — view all applications\n"
        "  /update — update an application status\n"
        "  /delete — delete an application\n"
        "  /summary — today's job search summary\n"
        "  /reminders — view upcoming reminders\n"
        "  /help — show this message"
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Hermes — Job Search Reminder Agent\n\n"
        "/add — log a new job application\n"
        "/list — list all your applications\n"
        "/update <id> — change application status\n"
        "/delete <id> — remove an application\n"
        "/summary — daily summary of your search\n"
        "/reminders — list pending reminders\n\n"
        "Automatic reminders:\n"
        "  • Follow-up after 7 days with no response\n"
        "  • Interview prep 24h before your interview\n"
        "  • Deadline alert 2 days before closing\n"
        "  • Daily summary every morning at 9:00 UTC"
    )
