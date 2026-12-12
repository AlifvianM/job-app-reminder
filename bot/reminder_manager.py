from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, delete
from sqlalchemy.orm import selectinload

from bot.config import FOLLOWUP_REMINDER_DAYS, INTERVIEW_PREP_HOURS, DEADLINE_ALERT_DAYS
from bot.database import (
    JobApplication, Reminder, ReminderType, User, async_session, AppStatus,
)


async def schedule_reminders_for_application(app_id: int, user: User) -> None:
    async with async_session() as session:
        result = await session.execute(
            select(JobApplication).where(JobApplication.id == app_id)
        )
        app = result.scalar_one_or_none()
        if not app:
            return

        # Remove existing unsent reminders for this app
        await session.execute(
            delete(Reminder).where(
                Reminder.application_id == app_id,
                Reminder.sent == False,  # noqa: E712
            )
        )

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        reminders_to_add: list[Reminder] = []

        # Follow-up reminder
        followup_at = datetime.combine(app.applied_date, datetime.min.time()) + timedelta(
            days=FOLLOWUP_REMINDER_DAYS
        )
        if followup_at > now and app.status == AppStatus.APPLIED:
            reminders_to_add.append(
                Reminder(
                    user_id=user.id,
                    application_id=app.id,
                    reminder_type=ReminderType.FOLLOWUP,
                    scheduled_at=followup_at,
                )
            )

        # Interview prep reminder
        if app.interview_date and app.interview_date > now:
            prep_at = app.interview_date - timedelta(hours=INTERVIEW_PREP_HOURS)
            if prep_at > now:
                reminders_to_add.append(
                    Reminder(
                        user_id=user.id,
                        application_id=app.id,
                        reminder_type=ReminderType.INTERVIEW_PREP,
                        scheduled_at=prep_at,
                    )
                )

        # Deadline alert
        if app.deadline:
            deadline_dt = datetime.combine(app.deadline, datetime.min.time())
            alert_at = deadline_dt - timedelta(days=DEADLINE_ALERT_DAYS)
            if alert_at > now:
                reminders_to_add.append(
                    Reminder(
                        user_id=user.id,
                        application_id=app.id,
                        reminder_type=ReminderType.DEADLINE,
                        scheduled_at=alert_at,
                    )
                )

        for r in reminders_to_add:
            session.add(r)
        await session.commit()


async def get_due_reminders() -> list[Reminder]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    async with async_session() as session:
        result = await session.execute(
            select(Reminder)
            .options(selectinload(Reminder.application), selectinload(Reminder.user))
            .where(Reminder.scheduled_at <= now, Reminder.sent == False)  # noqa: E712
        )
        return result.scalars().all()


async def mark_reminder_sent(reminder_id: int) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    async with async_session() as session:
        result = await session.execute(
            select(Reminder).where(Reminder.id == reminder_id)
        )
        reminder = result.scalar_one_or_none()
        if reminder:
            reminder.sent = True
            reminder.sent_at = now
            await session.commit()


def format_reminder_message(reminder: Reminder) -> str:
    app = reminder.application
    if reminder.reminder_type == ReminderType.FOLLOWUP:
        return (
            f"⏰ Follow-up reminder!\n\n"
            f"It's been {FOLLOWUP_REMINDER_DAYS} days since you applied to "
            f"{app.position} @ {app.company}.\n"
            f"Consider sending a follow-up email to check on your application status."
        )
    elif reminder.reminder_type == ReminderType.INTERVIEW_PREP:
        return (
            f"🗣️ Interview prep reminder!\n\n"
            f"Your interview for {app.position} @ {app.company} is in "
            f"{INTERVIEW_PREP_HOURS} hours "
            f"({app.interview_date.strftime('%Y-%m-%d %H:%M')}).\n"
            f"Time to review the company, prep your answers, and get ready!"
        )
    elif reminder.reminder_type == ReminderType.DEADLINE:
        return (
            f"⚠️ Deadline alert!\n\n"
            f"The application deadline for {app.position} @ {app.company} is in "
            f"{DEADLINE_ALERT_DAYS} days ({app.deadline}).\n"
            f"Make sure everything is submitted!"
        )
    return "Reminder for your job search."
