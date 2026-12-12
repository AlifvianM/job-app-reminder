from datetime import date, datetime

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from bot.database import (
    JobApplication, AppStatus, Reminder, User, async_session,
)
from bot.handlers.application import STATUS_EMOJI, STATUS_LABELS


async def _get_user(telegram_id: int):
    async with async_session() as session:
        from sqlalchemy import select as _select
        result = await session.execute(select(User).where(User.telegram_id == telegram_id))
        return result.scalar_one_or_none()


async def list_reminders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await _get_user(update.effective_user.id)
    if not user:
        await update.message.reply_text("Please /start first.")
        return

    async with async_session() as session:
        result = await session.execute(
            select(Reminder)
            .where(Reminder.user_id == user.id, Reminder.sent == False)  # noqa: E712
            .order_by(Reminder.scheduled_at)
        )
        reminders = result.scalars().all()

        if not reminders:
            await update.message.reply_text("No pending reminders.")
            return

        app_ids = {r.application_id for r in reminders if r.application_id}
        apps: dict[int, JobApplication] = {}
        if app_ids:
            ar = await session.execute(
                select(JobApplication).where(JobApplication.id.in_(app_ids))
            )
            for a in ar.scalars():
                apps[a.id] = a

    type_labels = {
        "followup": "Follow-up",
        "interview_prep": "Interview Prep",
        "deadline": "Deadline Alert",
        "daily_summary": "Daily Summary",
    }
    lines = ["Upcoming reminders:\n"]
    for r in reminders:
        label = type_labels.get(r.reminder_type.value, r.reminder_type.value)
        when = r.scheduled_at.strftime("%Y-%m-%d %H:%M")
        if r.application_id and r.application_id in apps:
            a = apps[r.application_id]
            lines.append(f"• [{when}] {label} — {a.position} @ {a.company}")
        else:
            lines.append(f"• [{when}] {label}")

    await update.message.reply_text("\n".join(lines))


async def daily_summary(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await _get_user(update.effective_user.id)
    if not user:
        await update.message.reply_text("Please /start first.")
        return
    msg = await build_daily_summary(user)
    await update.message.reply_text(msg)


async def build_daily_summary(user: User) -> str:
    today = date.today()
    async with async_session() as session:
        result = await session.execute(
            select(JobApplication)
            .where(JobApplication.user_id == user.id)
            .order_by(JobApplication.applied_date.desc())
        )
        apps = result.scalars().all()

    if not apps:
        return "No applications yet. Use /add to log your first one!"

    total = len(apps)
    by_status: dict[AppStatus, int] = {}
    upcoming_interviews = []
    expiring_deadlines = []

    for app in apps:
        by_status[app.status] = by_status.get(app.status, 0) + 1
        if app.interview_date and app.interview_date.date() >= today:
            upcoming_interviews.append(app)
        if app.deadline and (app.deadline - today).days <= 7 and app.deadline >= today:
            expiring_deadlines.append(app)

    lines = [
        f"📋 Job Search Summary — {today.strftime('%B %d, %Y')}",
        f"\nTotal applications: {total}",
        "",
        "Status breakdown:",
    ]
    for status, label in STATUS_LABELS.items():
        count = by_status.get(status, 0)
        if count:
            emoji = STATUS_EMOJI[status]
            lines.append(f"  {emoji} {label}: {count}")

    if upcoming_interviews:
        lines.append("\nUpcoming interviews:")
        for a in sorted(upcoming_interviews, key=lambda x: x.interview_date):
            lines.append(
                f"  🗓️ {a.position} @ {a.company} — "
                f"{a.interview_date.strftime('%Y-%m-%d %H:%M')}"
            )

    if expiring_deadlines:
        lines.append("\nDeadlines this week:")
        for a in sorted(expiring_deadlines, key=lambda x: x.deadline):
            days_left = (a.deadline - today).days
            lines.append(
                f"  ⚠️ {a.position} @ {a.company} — {a.deadline} "
                f"({days_left}d left)"
            )

    return "\n".join(lines)
