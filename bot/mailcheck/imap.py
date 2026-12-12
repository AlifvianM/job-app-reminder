"""Read-only IMAP access to Gmail. Messages are fetched with BODY.PEEK, so nothing is marked read."""
import asyncio
import hashlib
import imaplib
import re
import socket
from dataclasses import dataclass
from email import message_from_bytes, policy
from html import unescape

from bot.config import EMAIL_MAX_MESSAGES, IMAP_HOST, IMAP_PASSWORD, IMAP_USER
from bot.mailcheck.errors import MailCheckError

BODY_CHARS = 2000


@dataclass
class Mail:
    message_id: str
    sender: str
    subject: str
    received_at: str
    body: str


def _clean(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


def parse_message(raw: bytes) -> Mail:
    msg = message_from_bytes(raw, policy=policy.default)
    part = msg.get_body(preferencelist=("plain", "html"))
    try:
        body = part.get_content() if part else ""
    except Exception:  # undecodable charset etc.
        body = ""
    body = _clean(body)[:BODY_CHARS]
    sender, subject, date = str(msg["From"] or ""), str(msg["Subject"] or ""), str(msg["Date"] or "")
    # Dedup key: hash of the Message-ID header (headers can exceed the 64-char DB column).
    raw_id = str(msg["Message-ID"] or "").strip() or f"{sender}|{subject}|{date}"
    mid = hashlib.sha1(raw_id.encode()).hexdigest()
    return Mail(message_id=mid, sender=sender, subject=subject, received_at=date, body=body)


def _fetch_sync(since_epoch: int) -> list[Mail]:
    if not (IMAP_USER and IMAP_PASSWORD):
        raise MailCheckError("IMAP_USER / IMAP_PASSWORD are not set (use a Gmail App Password).")
    try:
        conn = imaplib.IMAP4_SSL(IMAP_HOST, timeout=60)
    except (OSError, socket.gaierror) as e:
        raise MailCheckError(f"Cannot reach IMAP server {IMAP_HOST}: {e}")
    try:
        try:
            conn.login(IMAP_USER, IMAP_PASSWORD)
        except imaplib.IMAP4.error as e:
            raise MailCheckError(
                f"IMAP login failed for {IMAP_USER}: {e}. Check IMAP_PASSWORD is a valid Gmail "
                "App Password (not your normal password) and that it was not revoked."
            )
        conn.select("INBOX", readonly=True)
        query = f'"after:{since_epoch} -from:me -category:promotions"'
        typ, data = conn.uid("SEARCH", "X-GM-RAW", query)
        if typ != "OK":
            raise MailCheckError(f"IMAP search failed: {data}")
        uids = data[0].split()[-EMAIL_MAX_MESSAGES:]  # highest UID = newest
        mails = []
        for uid in reversed(uids):
            typ, parts = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            if typ == "OK" and parts and isinstance(parts[0], tuple):
                mails.append(parse_message(parts[0][1]))
        return mails
    except imaplib.IMAP4.error as e:
        raise MailCheckError(f"IMAP error: {e}")
    finally:
        try:
            conn.logout()
        except Exception:
            pass


async def fetch_mail(since_epoch: int) -> list[Mail]:
    """Newest-first mail received after since_epoch (Gmail X-GM-RAW search)."""
    return await asyncio.to_thread(_fetch_sync, since_epoch)


def check_login() -> str:
    """For bot.doctor: log in and select INBOX; returns a short status string."""
    if not (IMAP_USER and IMAP_PASSWORD):
        raise MailCheckError("IMAP_USER / IMAP_PASSWORD are not set")
    conn = imaplib.IMAP4_SSL(IMAP_HOST, timeout=30)
    try:
        conn.login(IMAP_USER, IMAP_PASSWORD)
        conn.select("INBOX", readonly=True)
        return f"IMAP login OK ({IMAP_USER} @ {IMAP_HOST})"
    except imaplib.IMAP4.error as e:
        raise MailCheckError(f"IMAP login failed: {e}")
    finally:
        try:
            conn.logout()
        except Exception:
            pass
