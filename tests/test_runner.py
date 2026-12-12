from datetime import datetime

import pytest

from bot.mailcheck import runner
from bot.mailcheck.imap import Mail


def mails(n):
    return [Mail(f"id{i}", f"s{i}@x.com", f"subj{i}", "date", f"body{i}") for i in range(n)]


async def test_missing_cli_raises_helpful_error(monkeypatch):
    monkeypatch.setattr(runner, "CLAUDE_BIN", "definitely-not-a-real-binary")
    with pytest.raises(runner.MailCheckError, match="CLI not found"):
        await runner.claude_json("hi", {"type": "object"})


async def test_results_are_mapped_back_to_real_headers(monkeypatch):
    async def fetch(epoch):
        return mails(3)

    async def classify(prompt, schema):
        return {"emails": [
            {"id": 1, "category": "rejection", "summary": "no"},
            {"id": 99, "category": "offer", "summary": "invented id"},   # ignored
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
