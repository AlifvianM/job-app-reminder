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
