import logging
import os
import shutil

from telegram.ext import ApplicationBuilder, CommandHandler

from bot.config import CLAUDE_BIN, OWNER_TELEGRAM_ID, TELEGRAM_BOT_TOKEN
from bot.database import init_db
from bot.handlers.application import (
    add_conversation, delete_application, list_applications, update_conversation,
)
from bot.handlers.email import email_callback, email_command, email_text
from bot.handlers.reminders import daily_summary, list_reminders
from bot.handlers.start import help_cmd, start
from bot.scheduler import build_scheduler

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


async def on_error(update, context) -> None:
    """Last resort for exceptions inside handlers: log and tell the owner."""
    logger.error("Unhandled exception", exc_info=context.error)
    if OWNER_TELEGRAM_ID:
        try:
            await context.bot.send_message(
                OWNER_TELEGRAM_ID, f"⚠️ Hermes error: {type(context.error).__name__}: {str(context.error)[:300]}"
            )
        except Exception:
            logger.exception("Could not deliver error alert")


async def post_init(application) -> None:
    await init_db()
    if OWNER_TELEGRAM_ID and os.path.exists("/.dockerenv") and not shutil.which(CLAUDE_BIN):
        logger.warning(
            "Email monitoring is enabled but `%s` is not available in this container; "
            "checks will fail. Run the bot on the host instead.", CLAUDE_BIN,
        )
    scheduler = build_scheduler(application.bot)
    scheduler.start()
    application.bot_data["scheduler"] = scheduler
    logger.info("Hermes agent started.")


async def post_shutdown(application) -> None:
    scheduler = application.bot_data.get("scheduler")
    if scheduler:
        scheduler.shutdown(wait=False)


def main() -> None:
    app = (
        ApplicationBuilder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(add_conversation)
    app.add_handler(update_conversation)
    app.add_handler(CommandHandler("list", list_applications))
    app.add_handler(CommandHandler("delete", delete_application))
    app.add_handler(CommandHandler("reminders", list_reminders))
    app.add_handler(CommandHandler("summary", daily_summary))

    # Email monitoring (owner only). Keep email_text after the conversations (same group).
    app.add_handler(email_command)
    app.add_handler(email_text)
    app.add_handler(email_callback)

    app.add_error_handler(on_error)

    logger.info("Bot polling started.")
    app.run_polling()


if __name__ == "__main__":
    main()
