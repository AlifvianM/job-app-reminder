from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from bot.database import AppStatus, JobApplication, Reminder, ReminderType
from bot.reminder_manager import schedule_reminders_for_application


async def test_schedules_all_three_types(db, owner):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    async with db() as s:
        a = JobApplication(
            user_id=owner.id, company="Acme", position="Dev", status=AppStatus.APPLIED,
            applied_date=now.date(), interview_date=now + timedelta(days=5),
            deadline=(now + timedelta(days=10)).date(),
        )
        s.add(a)
        await s.commit()
        app_id = a.id

    await schedule_reminders_for_application(app_id, owner)
    async with db() as s:
        types = {r.reminder_type for r in (await s.execute(select(Reminder))).scalars()}
    assert types == {ReminderType.FOLLOWUP, ReminderType.INTERVIEW_PREP, ReminderType.DEADLINE}


async def test_no_followup_once_status_moves_on(db, owner):
    async with db() as s:
        a = JobApplication(user_id=owner.id, company="Acme", position="Dev",
                           status=AppStatus.REJECTED, applied_date=datetime.now(timezone.utc).replace(tzinfo=None).date())
        s.add(a)
        await s.commit()
        app_id = a.id
    await schedule_reminders_for_application(app_id, owner)
    async with db() as s:
        assert (await s.execute(select(Reminder))).scalars().all() == []
