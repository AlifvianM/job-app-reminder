from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from bot.database import (
    AppStatus, EmailCheckState, JobApplication, ProcessedEmail,
)
from bot.mailcheck import service
from bot.mailcheck.runner import MailCheckError


import pytest


@pytest.fixture(autouse=True)
def reset_alert_state():
    service._last_alert.update(text=None, at=None)


def email(mid="m1", category="interview_invite", app_id=None, **kw):
    return {"message_id": mid, "sender": "hr@acme.com", "subject": "Hello",
            "category": category, "summary": "summary", "matched_application_id": app_id, **kw}


async def add_app(db, user):
    async with db() as s:
        a = JobApplication(user_id=user.id, company="Acme", position="Dev",
                           applied_date=datetime.now(timezone.utc).replace(tzinfo=None).date(), status=AppStatus.APPLIED)
        s.add(a)
        await s.commit()
        return a.id


def fake_runner(monkeypatch, emails):
    calls = []

    async def run(apps, since):
        calls.append((apps, since))
        return list(emails)
    monkeypatch.setattr(service, "run_claude", run)
    return calls


async def test_notifies_once_and_dedupes(db, owner, bot, monkeypatch):
    app_id = await add_app(db, owner)
    fake_runner(monkeypatch, [email(app_id=app_id)])

    assert await service.check_inbox(bot) == 1
    assert bot.send_message.await_count == 1
    kwargs = bot.send_message.await_args.kwargs
    assert kwargs["reply_markup"] is not None          # status button for matched interview invite

    bot.send_message.reset_mock()
    assert await service.check_inbox(bot) == 0         # same message id again -> skipped
    bot.send_message.assert_not_awaited()


async def test_unknown_application_id_is_dropped_and_no_button(db, owner, bot, monkeypatch):
    fake_runner(monkeypatch, [email(app_id=12345)])
    await service.check_inbox(bot)
    assert bot.send_message.await_args.kwargs["reply_markup"] is None
    async with db() as s:
        row = (await s.execute(select(ProcessedEmail))).scalar_one()
        assert row.application_id is None


async def test_acknowledgements_hidden_by_default(db, owner, bot, monkeypatch):
    monkeypatch.setattr(service, "EMAIL_NOTIFY_ACKNOWLEDGEMENTS", False)
    fake_runner(monkeypatch, [email(category="acknowledgement")])
    assert await service.check_inbox(bot) == 0
    bot.send_message.assert_not_awaited()
    async with db() as s:  # still recorded so it never resurfaces
        assert (await s.execute(select(ProcessedEmail))).scalar_one()


async def test_empty_result_message_only_when_requested(db, owner, bot, monkeypatch):
    fake_runner(monkeypatch, [])
    await service.check_inbox(bot, notify_empty=False)
    bot.send_message.assert_not_awaited()
    await service.check_inbox(bot, notify_empty=True)
    assert "No replies" in bot.send_message.await_args.args[1]


async def test_lookback_reshows_seen_mail_and_keeps_watermark(db, owner, bot, monkeypatch):
    calls = fake_runner(monkeypatch, [email()])
    await service.check_inbox(bot)
    async with db() as s:
        before = (await s.get(EmailCheckState, owner.id)).last_checked_at

    bot.send_message.reset_mock()
    assert await service.check_inbox(bot, lookback_days=30) == 1   # shown again
    since = calls[-1][1]
    assert datetime.now(timezone.utc).replace(tzinfo=None) - since > timedelta(days=29)
    async with db() as s:
        assert (await s.get(EmailCheckState, owner.id)).last_checked_at == before
        assert len((await s.execute(select(ProcessedEmail))).scalars().all()) == 1


async def test_failure_is_reported_and_watermark_not_advanced(db, owner, bot, monkeypatch):
    async def boom(apps, since):
        raise MailCheckError("nope")
    monkeypatch.setattr(service, "run_claude", boom)
    assert await service.check_inbox(bot) is None
    assert "Email check failed" in bot.send_message.await_args.args[1]
    async with db() as s:
        assert await s.get(EmailCheckState, owner.id) is None


async def test_unexpected_exception_is_also_reported(db, owner, bot, monkeypatch):
    async def boom(apps, since):
        raise FileNotFoundError("claude")
    monkeypatch.setattr(service, "run_claude", boom)
    await service.check_inbox(bot)
    assert "Email check failed" in bot.send_message.await_args.args[1]


async def test_scheduled_failures_are_throttled_and_recovery_is_announced(db, owner, bot, monkeypatch):
    async def boom(apps, since):
        raise MailCheckError("IMAP login failed")
    monkeypatch.setattr(service, "run_claude", boom)

    await service.check_inbox(bot, scheduled=True)
    await service.check_inbox(bot, scheduled=True)           # same error within 6h: silent
    assert bot.send_message.await_count == 1
    await service.check_inbox(bot, scheduled=False)           # /news always answers
    assert bot.send_message.await_count == 2

    fake_runner(monkeypatch, [])
    await service.check_inbox(bot, scheduled=True)
    assert "working again" in bot.send_message.await_args.args[1]


LINKED = [["https://www.linkedin.com/jobs/view/4123456789/", "Senior AI Engineer"],
          ["https://evil.example/x", "Click"]]


def buttons(call):
    markup = call.kwargs.get("reply_markup")
    return [b for row in (markup.inline_keyboard if markup else []) for b in row]


async def test_job_alert_digest_has_open_buttons_for_allowed_links_only(db, owner, bot, monkeypatch):
    fake_runner(monkeypatch, [email(category="job_alert", links=LINKED, position="Senior AI Engineer", company="EY")])
    await service.check_inbox(bot)
    btns = buttons(bot.send_message.await_args)
    assert [b.url for b in btns] == ["https://www.linkedin.com/jobs/view/4123456789/"]
    assert "Senior AI Engineer" in btns[0].text


async def test_other_reply_gets_open_button_but_rejection_does_not(db, owner, bot, monkeypatch):
    fake_runner(monkeypatch, [email("a", category="other_reply", links=LINKED),
                              email("b", category="rejection", links=LINKED)])
    await service.check_inbox(bot)
    calls = bot.send_message.await_args_list
    assert [b.url for b in buttons(calls[0])] == ["https://www.linkedin.com/jobs/view/4123456789/"]
    assert buttons(calls[1]) == []


GMAIL = "https://mail.google.com/mail/?authuser=me%40gmail.com#search/rfc822msgid%3Aabc"


async def test_every_notification_gets_an_open_in_gmail_button(db, owner, bot, monkeypatch):
    fake_runner(monkeypatch, [email("a", category="rejection", gmail_url=GMAIL, links=[])])
    await service.check_inbox(bot)
    assert [b.url for b in buttons(bot.send_message.await_args)] == [GMAIL]


async def test_digest_has_job_buttons_plus_gmail_button(db, owner, bot, monkeypatch):
    fake_runner(monkeypatch, [email(category="job_alert", links=LINKED, gmail_url=GMAIL, position="Senior AI Engineer")])
    await service.check_inbox(bot)
    urls = [b.url for b in buttons(bot.send_message.await_args)]
    assert urls == ["https://www.linkedin.com/jobs/view/4123456789/", GMAIL]
