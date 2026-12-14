from datetime import datetime

import pytest

from bot.mailcheck import runner
from bot.mailcheck.imap import Mail


def mails(n):
    return [Mail(f"id{i}", f"s{i}@x.com", f"subj{i}", "date", f"body{i} text here") for i in range(n)]


async def test_missing_cli_raises_helpful_error(monkeypatch):
    monkeypatch.setattr(runner, "CLAUDE_BIN", "definitely-not-a-real-binary")
    with pytest.raises(runner.MailCheckError, match="CLI not found"):
        await runner.claude_json("hi", {"type": "object"})


async def test_results_are_mapped_back_to_real_headers(monkeypatch):
    async def fetch(epoch):
        return mails(3)

    async def classify(prompt, schema):
        return {"emails": [
            {"id": 1, "category": "rejection", "summary": "no", "confidence": 0.9, "evidence": "body1 text here"},
            {"id": 99, "category": "offer", "summary": "invented id", "confidence": 0.9, "evidence": "xxxxxxxxxx"},
        ]}
    monkeypatch.setattr(runner, "fetch_mail", fetch)
    monkeypatch.setattr(runner, "claude_json", classify)

    out = await runner.run_claude("", datetime(2026, 1, 1))
    assert len(out) == 1
    assert out[0]["message_id"] == "id1" and out[0]["sender"] == "s1@x.com"
    assert out[0]["subject"] == "subj1" and out[0]["category"] == "rejection"


async def test_batches_and_email_text_is_in_prompt(monkeypatch):
    monkeypatch.setattr(runner, "EMAIL_BATCH_SIZE", 2)
    prompts = []

    async def fetch(epoch):
        return mails(5)

    async def classify(prompt, schema):
        prompts.append(prompt)
        return {"emails": []}
    monkeypatch.setattr(runner, "fetch_mail", fetch)
    monkeypatch.setattr(runner, "claude_json", classify)

    await runner.run_claude("1 | Acme | Dev | applied", datetime(2026, 1, 1))
    assert len(prompts) == 3 and "body4" in prompts[2] and "Acme" in prompts[0]


def test_auth_failures_get_actionable_hint():
    assert "setup-token" in runner._explain_claude_failure("Invalid API key · Please run /login")
    assert "setup-token" not in runner._explain_claude_failure("rate limited")


def item(**kw):
    return {"id": 0, "category": "interview_invite", "summary": "s", "confidence": 0.9,
            "evidence": "we invite you to interview", **kw}


JOB = Mail("m", "hr@acme.com", "Next steps", "d", "Hello. We invite you to interview for the Dev role.")


def test_accept_good_item():
    assert runner.accept(item(), JOB) == (True, "")


def test_reject_low_confidence():
    ok, why = runner.accept(item(confidence=0.3), JOB)
    assert not ok and "confidence" in why


def test_reject_invented_evidence_quote():
    ok, why = runner.accept(item(evidence="congratulations on your promotion"), JOB)
    assert not ok and "evidence" in why


def test_evidence_match_ignores_case_and_whitespace():
    assert runner.accept(item(evidence="WE INVITE   you to  Interview"), JOB)[0]


def test_calendar_invite_needs_hiring_context():
    meeting = Mail("m", "boss@co.com", "Invitation: Weekly Sync", "d",
                   "Weekly Sync Monday 10:00 join with Google Meet", calendar_invite=True)
    ok, why = runner.accept(item(evidence="Weekly Sync Monday 10:00"), meeting)
    assert not ok and "calendar" in why
    interview = Mail("m", "hr@co.com", "Invitation: Interview - Backend Dev", "d",
                     "Technical interview with the team", calendar_invite=True)
    assert runner.accept(item(evidence="Technical interview with the team"), interview)[0]


def test_guard_drops_real_bca_card_mail_even_if_model_is_confident():
    bca = Mail("b", "Kartu Kredit BCA <kartukreditbca@bca.co.id>", "Informasi Permohonan Kartu Kredit BCA", "d",
               "Terima kasih atas permohonan Kartu Kredit BCA Anda. Permohonan Anda belum dapat kami setujui.")
    ok, why = runner.accept(item(category="rejection", confidence=1.0,
                                 evidence="Permohonan Anda belum dapat kami setujui"), bca)
    assert not ok and "bank" in why


def test_guard_drops_real_zuno_calendar_invite_even_if_model_is_confident():
    zuno = Mail("z", "Ermanu <e@gmail.com>", "Undangan diperbarui: TT/Zuno - Min 2026-12-13 15.30", "d",
                "Undangan diperbarui. TT/Zuno. Minggu 13 Desember 2026. Bergabung dengan Google Meet.",
                calendar_invite=True)
    ok, why = runner.accept(item(confidence=1.0, evidence="Bergabung dengan Google Meet"), zuno)
    assert not ok and "calendar" in why


def test_job_context_overrides_bank_keywords():
    m = Mail("j", "careers@bank-xyz.com", "Interview for Data Analyst", "d",
             "Your interview for the Data Analyst job at the bank is on Friday.")
    assert runner.accept(item(evidence="interview for the Data Analyst job"), m)[0]


def test_blocked_senders_env_list(monkeypatch):
    monkeypatch.setattr(runner, "EMAIL_BLOCKED_SENDERS", ["acme.com"])
    ok, why = runner.accept(item(), JOB)
    assert not ok and "BLOCKED" in why


def test_links_come_from_the_email_not_the_model():
    m = Mail("m", "x@y.com", "s", "d", "we invite you to interview", links=(("https://www.linkedin.com/jobs/view/123456789/", "Dev"),))
    out = []

    async def run():
        async def fetch(epoch):
            return [m]

        async def classify(head, data, schema):
            return {"emails": [item(id=0, links=[["https://evil.example/phish", "x"]])]}
        runner.fetch_mail, runner.classify = fetch, classify
        out.extend(await runner.run_claude("", __import__("datetime").datetime(2026, 1, 1)))
    import asyncio
    orig = (runner.fetch_mail, runner.classify)
    try:
        asyncio.run(run())
    finally:
        runner.fetch_mail, runner.classify = orig
    assert out[0]["links"] == [["https://www.linkedin.com/jobs/view/123456789/", "Dev"]]
