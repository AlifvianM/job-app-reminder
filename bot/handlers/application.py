from datetime import date, datetime
from typing import Optional

from sqlalchemy import select, delete
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, filters, CallbackQueryHandler,
)

from bot.database import JobApplication, AppStatus, User, async_session
from bot.reminder_manager import schedule_reminders_for_application

# ConversationHandler states
(COMPANY, POSITION, APPLIED_DATE, DEADLINE, INTERVIEW_DATE, JOB_URL, NOTES,
 UPDATE_FIELD, UPDATE_VALUE) = range(9)

STATUS_LABELS = {
    AppStatus.APPLIED: "Applied",
    AppStatus.INTERVIEW: "Interview",
    AppStatus.OFFER: "Offer",
    AppStatus.REJECTED: "Rejected",
    AppStatus.GHOSTED: "Ghosted",
    AppStatus.WITHDRAWN: "Withdrawn",
}

STATUS_EMOJI = {
    AppStatus.APPLIED: "📤",
    AppStatus.INTERVIEW: "🗣️",
    AppStatus.OFFER: "🎉",
    AppStatus.REJECTED: "❌",
    AppStatus.GHOSTED: "👻",
    AppStatus.WITHDRAWN: "🚫",
}


async def _get_user(telegram_id: int) -> Optional[User]:
    async with async_session() as session:
        result = await session.execute(select(User).where(User.telegram_id == telegram_id))
        return result.scalar_one_or_none()


# ── /add conversation ────────────────────────────────────────────────────────

async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("Company name?")
    return COMPANY


async def add_company(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["company"] = update.message.text.strip()
    await update.message.reply_text("Position / role title?")
    return POSITION


async def add_position(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["position"] = update.message.text.strip()
    await update.message.reply_text(
        "Date you applied (YYYY-MM-DD), or send /today for today:"
    )
    return APPLIED_DATE


async def add_applied_date(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if text.lower() in ("/today", "today"):
        context.user_data["applied_date"] = date.today()
    else:
        try:
            context.user_data["applied_date"] = date.fromisoformat(text)
        except ValueError:
            await update.message.reply_text("Invalid date. Use YYYY-MM-DD or /today:")
            return APPLIED_DATE
    await update.message.reply_text(
        "Application deadline (YYYY-MM-DD), or /skip to omit:"
    )
    return DEADLINE


async def add_deadline(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if text.lower() in ("/skip", "skip"):
        context.user_data["deadline"] = None
    else:
        try:
            context.user_data["deadline"] = date.fromisoformat(text)
        except ValueError:
            await update.message.reply_text("Invalid date. Use YYYY-MM-DD or /skip:")
            return DEADLINE
    await update.message.reply_text(
        "Interview date/time (YYYY-MM-DD HH:MM), or /skip:"
    )
    return INTERVIEW_DATE


async def add_interview_date(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if text.lower() in ("/skip", "skip"):
        context.user_data["interview_date"] = None
    else:
        try:
            context.user_data["interview_date"] = datetime.strptime(text, "%Y-%m-%d %H:%M")
        except ValueError:
            await update.message.reply_text(
                "Invalid format. Use YYYY-MM-DD HH:MM (e.g. 2025-01-15 14:00) or /skip:"
            )
            return INTERVIEW_DATE
    await update.message.reply_text("Job posting URL, or /skip:")
    return JOB_URL


async def add_job_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    context.user_data["job_url"] = None if text.lower() in ("/skip", "skip") else text
    await update.message.reply_text("Any notes (e.g. referral, salary range), or /skip:")
    return NOTES


async def add_notes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    context.user_data["notes"] = None if text.lower() in ("/skip", "skip") else text
    return await _save_application(update, context)


async def _save_application(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    tg_user = update.effective_user
    user = await _get_user(tg_user.id)
    if not user:
        await update.message.reply_text("Please /start first.")
        return ConversationHandler.END

    async with async_session() as session:
        app = JobApplication(
            user_id=user.id,
            company=context.user_data["company"],
            position=context.user_data["position"],
            applied_date=context.user_data["applied_date"],
            deadline=context.user_data.get("deadline"),
            interview_date=context.user_data.get("interview_date"),
            job_url=context.user_data.get("job_url"),
            notes=context.user_data.get("notes"),
            status=AppStatus.APPLIED,
        )
        session.add(app)
        await session.commit()
        await session.refresh(app)
        app_id = app.id

    await schedule_reminders_for_application(app_id, user)
    await update.message.reply_text(
        f"Logged application #{app_id}: {context.user_data['position']} @ "
        f"{context.user_data['company']}. I'll remind you to follow up!"
    )
    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END


add_conversation = ConversationHandler(
    entry_points=[CommandHandler("add", add_start)],
    states={
        COMPANY: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_company)],
        POSITION: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_position)],
        APPLIED_DATE: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, add_applied_date),
            CommandHandler("today", add_applied_date),
        ],
        DEADLINE: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, add_deadline),
            CommandHandler("skip", add_deadline),
        ],
        INTERVIEW_DATE: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, add_interview_date),
            CommandHandler("skip", add_interview_date),
        ],
        JOB_URL: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, add_job_url),
            CommandHandler("skip", add_job_url),
        ],
        NOTES: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, add_notes),
            CommandHandler("skip", add_notes),
        ],
    },
    fallbacks=[CommandHandler("cancel", cancel)],
)


# ── /list ────────────────────────────────────────────────────────────────────

async def list_applications(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await _get_user(update.effective_user.id)
    if not user:
        await update.message.reply_text("Please /start first.")
        return

    async with async_session() as session:
        result = await session.execute(
            select(JobApplication)
            .where(JobApplication.user_id == user.id)
            .order_by(JobApplication.applied_date.desc())
        )
        apps = result.scalars().all()

    if not apps:
        await update.message.reply_text("No applications yet. Use /add to log one.")
        return

    lines = ["Your job applications:\n"]
    for app in apps:
        emoji = STATUS_EMOJI.get(app.status, "•")
        lines.append(
            f"{emoji} #{app.id} {app.position} @ {app.company}\n"
            f"   Status: {STATUS_LABELS[app.status]} | Applied: {app.applied_date}"
        )
        if app.interview_date:
            lines.append(f"   Interview: {app.interview_date.strftime('%Y-%m-%d %H:%M')}")
        if app.deadline:
            lines.append(f"   Deadline: {app.deadline}")

    await update.message.reply_text("\n".join(lines))


# ── /update <id> ─────────────────────────────────────────────────────────────

async def update_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    args = context.args
    if not args:
        await update.message.reply_text("Usage: /update <application_id>")
        return ConversationHandler.END

    try:
        app_id = int(args[0])
    except ValueError:
        await update.message.reply_text("Invalid ID.")
        return ConversationHandler.END

    user = await _get_user(update.effective_user.id)
    if not user:
        await update.message.reply_text("Please /start first.")
        return ConversationHandler.END

    async with async_session() as session:
        result = await session.execute(
            select(JobApplication).where(
                JobApplication.id == app_id, JobApplication.user_id == user.id
            )
        )
        app = result.scalar_one_or_none()

    if not app:
        await update.message.reply_text(f"Application #{app_id} not found.")
        return ConversationHandler.END

    context.user_data["update_app_id"] = app_id
    keyboard = [
        [InlineKeyboardButton(f"{STATUS_EMOJI[s]} {l}", callback_data=f"status:{s.value}")]
        for s, l in STATUS_LABELS.items()
    ]
    keyboard.append([InlineKeyboardButton("Cancel", callback_data="status:cancel")])
    await update.message.reply_text(
        f"Updating #{app_id}: {app.position} @ {app.company}\nNew status:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return UPDATE_FIELD


async def update_field_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "status:cancel":
        await query.edit_message_text("Cancelled.")
        return ConversationHandler.END

    new_status = data.split(":", 1)[1]
    app_id = context.user_data["update_app_id"]
    user = await _get_user(update.effective_user.id)

    async with async_session() as session:
        result = await session.execute(
            select(JobApplication).where(
                JobApplication.id == app_id, JobApplication.user_id == user.id
            )
        )
        app = result.scalar_one_or_none()
        if app:
            app.status = AppStatus(new_status)
            await session.commit()
            await session.refresh(app)

    if app:
        emoji = STATUS_EMOJI.get(AppStatus(new_status), "•")
        await query.edit_message_text(
            f"{emoji} Updated #{app_id}: {app.position} @ {app.company} → "
            f"{STATUS_LABELS[AppStatus(new_status)]}"
        )
        if AppStatus(new_status) == AppStatus.INTERVIEW and app.interview_date:
            await schedule_reminders_for_application(app_id, user)
    else:
        await query.edit_message_text("Application not found.")

    return ConversationHandler.END


update_conversation = ConversationHandler(
    entry_points=[CommandHandler("update", update_start)],
    states={
        UPDATE_FIELD: [CallbackQueryHandler(update_field_callback, pattern=r"^status:")],
    },
    fallbacks=[CommandHandler("cancel", cancel)],
)


# ── /delete <id> ─────────────────────────────────────────────────────────────

async def delete_application(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args
    if not args:
        await update.message.reply_text("Usage: /delete <application_id>")
        return

    try:
        app_id = int(args[0])
    except ValueError:
        await update.message.reply_text("Invalid ID.")
        return

    user = await _get_user(update.effective_user.id)
    if not user:
        await update.message.reply_text("Please /start first.")
        return

    async with async_session() as session:
        result = await session.execute(
            select(JobApplication).where(
                JobApplication.id == app_id, JobApplication.user_id == user.id
            )
        )
        app = result.scalar_one_or_none()
        if not app:
            await update.message.reply_text(f"Application #{app_id} not found.")
            return
        await session.execute(
            delete(JobApplication).where(JobApplication.id == app_id)
        )
        await session.commit()

    await update.message.reply_text(f"Deleted application #{app_id}.")
