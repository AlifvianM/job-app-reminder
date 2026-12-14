"""Read-only IMAP access to Gmail. Messages are fetched with BODY.PEEK, so nothing is marked read."""
import asyncio
import hashlib
import imaplib
import re
import socket
from dataclasses import dataclass
from email import message_from_bytes, policy
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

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
    calendar_invite: bool = False  # Google/Outlook calendar invitation (text/calendar part or subject)
    links: tuple = ()  # ((url, label), ...) found in the mail, tracking stripped, best first
    rfc_id: str = ""  # Message-ID header without <>, used to deep-link to the mail in Gmail


def _clean(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


MAX_LINKS = 25
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
_NOISE = re.compile(r"unsubscribe|optout|opt-out|privacy|/help|preferences|/legal|\.(png|jpe?g|gif|svg)(\?|$)|/emimp/|pixel", re.I)
_GENERIC_LABEL = re.compile(r"^(view|see|apply|lihat|lamar|open|buka|click|klik|here|disini|di sini|job|pekerjaan)\b", re.I)
_LI_JOB = re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?:[\w%.~-]*?-)?(\d{6,})", re.I)
_LI_CURRENT = re.compile(r"currentJobId=(\d{6,})", re.I)


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list[tuple[str, str]] = []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.found.append((self._href, re.sub(r"\s+", " ", "".join(self._text)).strip()))
        if tag == "a":
            self._href = None


def canonical_url(url: str) -> str:
    """Strip tracking: LinkedIn job links become https://www.linkedin.com/jobs/view/<id>/, others lose utm_* params."""
    url = unescape(url).rstrip(".,;:)")
    m = _LI_JOB.search(url) or (_LI_CURRENT.search(url) if "linkedin.com" in url.lower() else None)
    if m:
        return f"https://www.linkedin.com/jobs/view/{m.group(1)}/"
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.netloc:
        return ""
    q = [(k, v) for k, v in parse_qsl(u.query) if not k.lower().startswith(("utm_", "trk", "tracking", "refid", "midtoken"))]
    return urlunparse(u._replace(query=urlencode(q), fragment=""))


def extract_links(msg) -> tuple:
    raw: list[tuple[str, str]] = []
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype not in ("text/html", "text/plain"):
            continue
        try:
            text = part.get_content()
        except Exception:
            continue
        if ctype == "text/html":
            parser = _Anchors()
            try:
                parser.feed(text)
            except Exception:
                pass
            raw += parser.found
        raw += [(u, "") for u in _URL_RE.findall(text)]
    best: dict[str, str] = {}
    for url, label in raw:
        if _NOISE.search(url):
            continue
        url = canonical_url(url)
        if not url:
            continue
        label = label if label and not _GENERIC_LABEL.match(label) else ""
        if url not in best or (label and not best[url]):
            best[url] = label
    return tuple(best.items())[:MAX_LINKS]


# A URL is only offered as "Open job" if its path looks like a job page. Opaque tracking redirects
# (e.g. url.jobstreet.com/ss/c/...) can lead to the homepage, an ad or "rate your employer".
_JOB_PATH = re.compile(r"/(jobs?|job-|view|vacanc|careers?|lowongan|positions?|openings?|postings?|apply)\b|/jobs/", re.I)


def gmail_link(rfc_id: str) -> str:
    """Link that opens a Gmail search for exactly this message (works in browser and, usually, the Gmail app)."""
    if not rfc_id:
        return ""
    account = f"?authuser={quote(IMAP_USER)}" if IMAP_USER else ""
    return f"https://mail.google.com/mail/{account}#search/rfc822msgid%3A{quote(rfc_id, safe='')}"


def job_links(links, hosts) -> list[tuple[str, str]]:
    """Links worth an 'Open job' button: allowed job host (LinkedIn: only /jobs/view/), best first."""
    out = []
    for url, label in links:
        u = urlparse(url)
        host = u.netloc.lower().split(":")[0]
        if not any(host == h or host.endswith("." + h) for h in hosts):
            continue
        if host.endswith("linkedin.com") and "/jobs/view/" not in u.path:
            continue
        if not _JOB_PATH.search(u.path):
            continue
        out.append((url, label))
    out.sort(key=lambda x: "/jobs/view/" not in x[0])  # stable: direct job pages first
    return out


_CAL_SUBJECT = re.compile(r"^(updated |accepted |declined )?(invitation|undangan)\b", re.I)


def parse_message(raw: bytes) -> Mail:
    msg = message_from_bytes(raw, policy=policy.default)
    has_ics = any(p.get_content_type() == "text/calendar" for p in msg.walk())
    part = msg.get_body(preferencelist=("plain", "html"))
    try:
        body = part.get_content() if part else ""
    except Exception:  # undecodable charset etc.
        body = ""
    body = _clean(body)[:BODY_CHARS]
    sender, subject, date = str(msg["From"] or ""), str(msg["Subject"] or ""), str(msg["Date"] or "")
    # Dedup key: hash of the Message-ID header (headers can exceed the 64-char DB column).
    rfc_id = str(msg["Message-ID"] or "").strip().strip("<>").strip()
    raw_id = rfc_id or f"{sender}|{subject}|{date}"
    mid = hashlib.sha1(raw_id.encode()).hexdigest()
    return Mail(
        message_id=mid, sender=sender, subject=subject, received_at=date, body=body,
        calendar_invite=has_ics or bool(_CAL_SUBJECT.match(subject.strip())),
        links=extract_links(msg), rfc_id=rfc_id,
    )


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
