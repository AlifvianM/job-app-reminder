"""Inbox check: ask Claude for application-related mail, dedupe, store, notify via Telegram."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup

from bot.config import (
    EMAIL_INITIAL_LOOKBACK_DAYS, EMAIL_LINK_HOSTS, EMAIL_NOTIFY_ACKNOWLEDGEMENTS,
    EMAIL_NOTIFY_JOB_ALERTS, OWNER_TELEGRAM_ID,
)
from bot.database import (
    AppStatus, EmailCheckState, JobApplication, ProcessedEmail, User, async_session,
)
from bot.mailcheck.imap import job_links
from bot.mailcheck.runner import MailCheckError, run_claude

logger = logging.getLogger(__name__)

_lock = asyncio.Lock()  # one check at a time (scheduler vs /news)

CATEGORY_EMOJI = {
    "interview_invite": "🗣️", "assessment": "📝", "offer": "🎉", "rejection": "❌",
    "info_request": "❓", "recruiter_outreach": "👋", "acknowledgement": "📬", "status_update": "👀", "job_alert": "📰", "other_reply": "✉️",
}
LINK_CATEGORIES = {"job_alert", "recruiter_outreach", "status_update", "other_reply"}
MAX_ALERT_BUTTONS = 8


def _button_label(prefix: str, label: str, fallback: str) -> str:
    return f"{prefix} {label or fallback}"[:60]  # Telegram truncates long labels anyway


def _links(e: dict) -> list:
    """Job links from the email itself (host allowlist; the model never supplies URLs)."""
    return job_links([tuple(l) for l in e.get("links", [])], EMAIL_LINK_HOSTS)


SUGGESTED_STATUS = {
    "interview_invite": AppStatus.INTERVIEW, "assessment": AppStatus.INTERVIEW,
    "offer": AppStatus.OFFER, "rejection": AppStatus.REJECTED,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


ALERT_REPEAT = timedelta(hours=6)
# Last alert sent for a failing *scheduled* check: stops an hourly job from spamming the same error.
_last_alert: dict = {"text": None, "at": None}


def _should_alert(text: str, scheduled: bool) -> bool:
    if not scheduled:
        return True  # the user asked (/news): always answer
    same = _last_alert["text"] == text and _last_alert["at"] and _utcnow() - _last_alert["at"] < ALERT_REPEAT
    if same:
        return False
    _last_alert.update(text=text, at=_utcnow())
    return True


async def check_inbox(
    bot: Bot, notify_empty: bool = False, lookback_days: Optional[int] = None,
    scheduled: bool = False,
) -> Optional[int]:
    """lookback_days: explicit history query (re-reports already-seen mail, leaves the watermark alone).
    scheduled: called by the scheduler; repeated identical failures are alerted at most every 6h.
    Returns the number of new emails reported, or None if the check was skipped/failed."""
    if not OWNER_TELEGRAM_ID:
        return None
    if _lock.locked():
        await _say(bot, None, "A mail check is already running.")
        return None
    async with _lock:
        async with async_session() as session:
            user = (await session.execute(
                select(User).where(User.telegram_id == OWNER_TELEGRAM_ID)
            )).scalar_one_or_none()
            if not user:
                logger.warning("OWNER_TELEGRAM_ID has not sent /start yet; skipping mail check")
                return None
            state = await session.get(EmailCheckState, user.id)
            apps = (await session.execute(
                select(JobApplication).where(JobApplication.user_id == user.id)
            )).scalars().all()

        started = _utcnow()
        history = lookback_days is not None
        if history:
            since = started - timedelta(days=lookback_days)
        else:
            since = state.last_checked_at if state else started - timedelta(days=EMAIL_INITIAL_LOOKBACK_DAYS)
        app_lines = "\n".join(f"{a.id} | {a.company} | {a.position} | {a.status.value}" for a in apps)

        try:
            emails = await run_claude(app_lines, since)
        except Exception as e:  # MailCheckError or anything unexpected: never fail silently
            logger.exception("Mail check failed")
            text = f"⚠️ Email check failed: {str(e)[:400]}"
            if _should_alert(text, scheduled):
                await bot.send_message(user.chat_id, text)
            return None

        if scheduled and _last_alert["text"]:
            _last_alert.update(text=None, at=None)
            await bot.send_message(user.chat_id, "✅ Email checks are working again.")

        app_ids = {a.id for a in apps}
        new = []
        async with async_session() as session:
            for e in emails:
                mid = e["message_id"]
                seen = (await session.execute(
                    select(ProcessedEmail.id).where(ProcessedEmail.gmail_message_id == mid)
                )).first()
                app_id = e.get("matched_application_id")
                app_id = app_id if app_id in app_ids else None
                e["matched_application_id"] = app_id
                if history:  # explicit lookback: show everything, record nothing
                    new.append(e)
                    continue
                if seen:
                    continue
                session.add(ProcessedEmail(
                    gmail_message_id=mid, user_id=user.id,
                    application_id=app_id, category=e["category"],
                ))
                new.append(e)
            # Advance the watermark only after a successful scheduled/normal run.
            if history:
                pass
            elif state:
                (await session.get(EmailCheckState, user.id)).last_checked_at = started
            else:
                session.add(EmailCheckState(user_id=user.id, last_checked_at=started))
            await session.commit()

        alerts = [e for e in new if e["category"] == "job_alert"]
        shown = [
            e for e in new
            if e["category"] != "job_alert"
            and (e["category"] != "acknowledgement" or EMAIL_NOTIFY_ACKNOWLEDGEMENTS)
        ]
        by_id = {a.id: a for a in apps}
        for e in shown:
            await _notify(bot, user.chat_id, e, by_id.get(e["matched_application_id"]))
        if alerts and EMAIL_NOTIFY_JOB_ALERTS:  # one digest instead of a message per recommendation
            lines = [f"📰 {len(alerts)} job recommendation(s)", ""]
            rows = []
            for e in alerts:
                name = e.get("position") or e["subject"]
                lines.append(f"• {name} @ {e.get('company') or '?'}")
                for url, label in _links(e)[:3]:
                    if len(rows) < MAX_ALERT_BUTTONS:
                        rows.append([InlineKeyboardButton(_button_label("🔗", label, name), url=url)])
                if e.get("gmail_url") and len(rows) < MAX_ALERT_BUTTONS:
                    rows.append([InlineKeyboardButton(_button_label("📧", name, "Open in Gmail"), url=e["gmail_url"])])
            await bot.send_message(
                user.chat_id, "\n".join(lines)[:4000],
                reply_markup=InlineKeyboardMarkup(rows) if rows else None,
            )
            shown = shown + alerts
        if not shown and notify_empty:
            await bot.send_message(user.chat_id, "📭 No replies to your applications found" + (f" in the past {lookback_days} days." if history else " since the last check."))
        return len(shown)


async def _notify(bot: Bot, chat_id: int, e: dict, app: Optional[JobApplication]) -> None:
    emoji = CATEGORY_EMOJI.get(e["category"], "✉️")
    label = e["category"].replace("_", " ").title()
    lines = [f"{emoji} {label}", f"From: {e['sender']}", f"Subject: {e['subject']}"]
    if app:
        lines.append(f"Application: #{app.id} {app.position} @ {app.company}")
    else:
        lines.append(f"Application: not tracked ({e.get('position') or '?'} @ {e.get('company') or '?'})")
    lines += ["", e["summary"]]
    if e.get("action_needed"):
        lines.append(f"➡️ {e['action_needed']}")

    rows = []
    status = SUGGESTED_STATUS.get(e["category"])
    if app and status and app.status != status:
        rows.append([
            InlineKeyboardButton(f"Mark #{app.id} as {status.value}", callback_data=f"emailstatus:{app.id}:{status.value}"),
            InlineKeyboardButton("Dismiss", callback_data="emailstatus:dismiss"),
        ])
    if e["category"] in LINK_CATEGORIES:
        for url, label in _links(e)[:2]:
            rows.append([InlineKeyboardButton(_button_label("🔗 Open:", label, "job page"), url=url)])
    if e.get("gmail_url"):  # always available: opens this exact mail in Gmail
        rows.append([InlineKeyboardButton("📧 Open in Gmail", url=e["gmail_url"])])
    markup = InlineKeyboardMarkup(rows) if rows else None
    # Plain text on purpose: email content must not be interpreted as Telegram markup.
    await bot.send_message(chat_id, "\n".join(lines)[:4000], reply_markup=markup)


async def _say(bot: Bot, chat_id: Optional[int], text: str) -> None:
    if chat_id:
        await bot.send_message(chat_id, text)
