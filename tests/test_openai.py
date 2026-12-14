import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import openai
import pytest

from bot.mailcheck import runner
from bot.mailcheck.imap import Mail


def fake_client(content=None, refusal=None, exc=None):
    create = AsyncMock(side_effect=exc) if exc else AsyncMock(return_value=SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, refusal=refusal))]))
    client = MagicMock()
    client.chat.completions.create = create
    return client, create


@pytest.fixture(autouse=True)
def openai_on(monkeypatch):
    monkeypatch.setattr(runner, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(runner, "OPENAI_API_KEY", "sk-test")


def api_error(cls, status):
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    return cls("boom", response=httpx.Response(status, request=req), body=None)


def test_strict_schema_requires_every_property_and_forbids_extras():
    s = runner._strict(runner.SCHEMA)
    item = s["properties"]["emails"]["items"]
    assert set(item["required"]) == set(item["properties"])
    assert item["additionalProperties"] is False and s["additionalProperties"] is False
    assert "required" in runner.SCHEMA["properties"]["emails"]["items"]  # original untouched
    assert runner.SCHEMA["properties"]["emails"]["items"]["required"] == ["id", "category", "summary", "confidence", "evidence"]


async def test_openai_call_sends_instructions_as_system_and_emails_as_user(monkeypatch):
    client, create = fake_client(content=json.dumps({"emails": []}))
    monkeypatch.setattr(runner, "_openai_client", lambda: client)
    out = await runner.openai_json("RULES", "EMAILS", runner.SCHEMA)
    assert out == {"emails": []}
    kw = create.await_args.kwargs
    assert [m["role"] for m in kw["messages"]] == ["system", "user"]
    assert kw["messages"][0]["content"] == "RULES" and kw["messages"][1]["content"] == "EMAILS"
    assert kw["response_format"]["json_schema"]["strict"] is True
    assert "tools" not in kw                          # the model never gets tools


async def test_run_claude_uses_openai_and_maps_back_headers(monkeypatch):
    async def fetch(epoch):
        return [Mail("h1", "hr@acme.com", "Interview", "d", "come on in for the interview")]
    client, _ = fake_client(content=json.dumps({"emails": [
        {"id": 0, "category": "interview_invite", "company": "Acme", "position": "Dev",
         "summary": "invite", "action_needed": "", "matched_application_id": None,
         "confidence": 0.9, "evidence": "come on in for the interview"}]}))
    monkeypatch.setattr(runner, "fetch_mail", fetch)
    monkeypatch.setattr(runner, "_openai_client", lambda: client)
    from datetime import datetime
    out = await runner.run_claude("", datetime(2026, 1, 1))
    assert out[0]["message_id"] == "h1" and out[0]["sender"] == "hr@acme.com"


@pytest.mark.parametrize("exc,expect", [
    (api_error(openai.AuthenticationError, 401), "rejected OPENAI_API_KEY"),
    (api_error(openai.RateLimitError, 429), "no credit"),
    (api_error(openai.NotFoundError, 404), "OPENAI_MODEL"),
])
async def test_openai_errors_become_actionable_messages(monkeypatch, exc, expect):
    client, _ = fake_client(exc=exc)
    monkeypatch.setattr(runner, "_openai_client", lambda: client)
    with pytest.raises(runner.MailCheckError, match=expect):
        await runner.openai_json("s", "u", runner.SCHEMA)


async def test_refusal_and_bad_json_and_missing_key(monkeypatch):
    client, _ = fake_client(content=None, refusal="no")
    monkeypatch.setattr(runner, "_openai_client", lambda: client)
    with pytest.raises(runner.MailCheckError, match="refused"):
        await runner.openai_json("s", "u", runner.SCHEMA)
    client, _ = fake_client(content="not json")
    monkeypatch.setattr(runner, "_openai_client", lambda: client)
    with pytest.raises(runner.MailCheckError, match="invalid JSON"):
        await runner.openai_json("s", "u", runner.SCHEMA)
    monkeypatch.setattr(runner, "OPENAI_API_KEY", "")
    with pytest.raises(runner.MailCheckError, match="not set"):
        await runner.openai_json("s", "u", runner.SCHEMA)
