from email.message import EmailMessage

from bot.mailcheck.imap import parse_message


def raw(**headers) -> bytes:
    m = EmailMessage()
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    m.set_content("Hi,\n\nWe would like to invite you to an interview.\n")
    return m.as_bytes()


def test_parse_plain_message():
    mail = parse_message(raw(From="HR <hr@acme.com>", Subject="Interview", Date="Mon, 1 Dec 2026 10:00:00 +0000",
                             Message_ID="<abc@acme.com>"))
    assert mail.sender == "HR <hr@acme.com>"
    assert mail.subject == "Interview"
    assert "invite you to an interview" in mail.body
    assert len(mail.message_id) == 40  # sha1 hex fits the 64-char column


def test_same_message_id_gives_same_key_and_missing_id_is_stable():
    a = parse_message(raw(From="a@x.com", Subject="S", Message_ID="<same@x>"))
    b = parse_message(raw(From="b@x.com", Subject="T", Message_ID="<same@x>"))
    assert a.message_id == b.message_id
    c = parse_message(raw(From="a@x.com", Subject="S", Date="d"))
    d = parse_message(raw(From="a@x.com", Subject="S", Date="d"))
    assert c.message_id == d.message_id


def test_html_only_body_is_stripped():
    m = EmailMessage()
    m["From"], m["Subject"] = "x@y.com", "Hi"
    m.set_content("<html><style>p{}</style><body><p>Your <b>offer</b> &amp; contract</p></body></html>", subtype="html")
    assert parse_message(m.as_bytes()).body == "Your offer & contract"


def test_long_body_is_truncated():
    m = EmailMessage()
    m["From"] = "x@y.com"
    m.set_content("word " * 5000)
    assert len(parse_message(m.as_bytes()).body) <= 2000


def test_app_password_spaces_are_stripped(monkeypatch):
    import importlib

    import bot.config as config
    monkeypatch.setenv("IMAP_PASSWORD", "abcd efgh ijkl mnop")
    try:
        assert importlib.reload(config).IMAP_PASSWORD == "abcdefghijklmnop"
    finally:
        monkeypatch.delenv("IMAP_PASSWORD")
        importlib.reload(config)


def test_calendar_invites_are_flagged():
    assert parse_message(raw(From="a@x.com", Subject="Invitation: Weekly Sync @ Mon", Message_ID="<1>")).calendar_invite
    assert parse_message(raw(From="a@x.com", Subject="Updated invitation: Standup", Message_ID="<2>")).calendar_invite
    m = EmailMessage()
    m["From"], m["Subject"] = "a@x.com", "Sync"
    m.set_content("text")
    m.add_attachment("BEGIN:VCALENDAR\nEND:VCALENDAR", subtype="calendar")
    assert parse_message(m.as_bytes()).calendar_invite
    assert not parse_message(raw(From="a@x.com", Subject="Interview", Message_ID="<3>")).calendar_invite


from bot.mailcheck.imap import canonical_url, job_links  # noqa: E402

HOSTS = ["linkedin.com", "greenhouse.io"]


def test_canonical_linkedin_urls_drop_tracking():
    want = "https://www.linkedin.com/jobs/view/4123456789/"
    assert canonical_url("https://www.linkedin.com/comm/jobs/view/4123456789/?trackingId=abc&refId=x&midToken=y") == want
    assert canonical_url("https://id.linkedin.com/jobs/view/senior-ai-engineer-at-ey-4123456789?trk=eml") == want
    assert canonical_url("https://www.linkedin.com/comm/jobs/search?currentJobId=4123456789&f=1") == want
    assert canonical_url("https://boards.greenhouse.io/acme/jobs/1?utm_source=x&gh_jid=1") == "https://boards.greenhouse.io/acme/jobs/1?gh_jid=1"
    assert canonical_url("javascript:alert(1)") == ""


def test_extract_links_from_html_email():
    html = (
        '<html><body><a href="https://www.linkedin.com/comm/jobs/view/4123456789/?trackingId=a">Senior AI Engineer</a>'
        '<a href="https://www.linkedin.com/comm/jobs/view/4123456789/?trackingId=b">View job</a>'
        '<a href="https://www.linkedin.com/comm/jobs/view/999999999/?x=1">AI Product Engineer</a>'
        '<a href="https://www.linkedin.com/psettings/email-unsubscribe?x=1">Unsubscribe</a>'
        '<a href="https://evil.example/login">Update payment</a></body></html>'
    )
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"] = "jobs@linkedin.com", "Jobs", "<l1>"
    m.set_content("jobs", subtype="html") if False else m.set_content(html, subtype="html")
    mail = parse_message(m.as_bytes())
    urls = dict(mail.links)
    assert urls["https://www.linkedin.com/jobs/view/4123456789/"] == "Senior AI Engineer"   # generic "View job" label ignored
    assert urls["https://www.linkedin.com/jobs/view/999999999/"] == "AI Product Engineer"
    assert not any("unsubscribe" in u for u in urls)
    good = job_links(mail.links, HOSTS)
    assert [u for u, _ in good] == [
        "https://www.linkedin.com/jobs/view/4123456789/", "https://www.linkedin.com/jobs/view/999999999/"]  # evil.example excluded


def test_job_links_allowlist_and_linkedin_path():
    links = (("https://www.linkedin.com/feed/", ""), ("https://boards.greenhouse.io/a/jobs/1", "Role"),
             ("https://greenhouse.io.evil.com/x", ""), ("https://www.linkedin.com/jobs/view/123456789/", "J"))
    got = [u for u, _ in job_links(links, HOSTS)]
    assert got == ["https://www.linkedin.com/jobs/view/123456789/", "https://boards.greenhouse.io/a/jobs/1"]


from bot.mailcheck.imap import gmail_link  # noqa: E402


def test_opaque_tracking_redirects_are_not_job_links():
    links = (("https://url.jobstreet.com/ss/c/u001.giR8aqc0ulT21msLt", ""),
             ("https://id.jobstreet.com/job/81234567", "Data Scientist"),
             ("https://www.linkedin.com/jobs/view/123456789/", "AI Engineer"))
    got = [u for u, _ in job_links(links, ["jobstreet.com", "linkedin.com"])]
    assert got == ["https://www.linkedin.com/jobs/view/123456789/", "https://id.jobstreet.com/job/81234567"]


def test_gmail_link_targets_the_exact_message(monkeypatch):
    import bot.mailcheck.imap as imap
    monkeypatch.setattr(imap, "IMAP_USER", "me@gmail.com")
    url = gmail_link("abc123@mail.gmail.com")
    assert url == "https://mail.google.com/mail/?authuser=me%40gmail.com#search/rfc822msgid%3Aabc123%40mail.gmail.com"
    assert gmail_link("") == ""


def test_parse_message_keeps_rfc_id_without_brackets():
    assert parse_message(raw(From="a@x.com", Subject="S", Message_ID="<abc@x.com>")).rfc_id == "abc@x.com"
