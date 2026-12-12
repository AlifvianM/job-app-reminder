from datetime import datetime

import pytest

from bot.mailcheck import runner


async def test_missing_cli_raises_helpful_error(monkeypatch):
    monkeypatch.setattr(runner, "CLAUDE_BIN", "definitely-not-a-real-binary")
    with pytest.raises(runner.MailCheckError, match="CLI not found"):
        await runner.run_claude("", datetime(2026, 1, 1))
