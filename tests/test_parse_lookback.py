import pytest

from bot.handlers.email import parse_lookback


@pytest.mark.parametrize("text,days", [
    ("30", 30),
    ("past month", 30),
    ("Any replies from companies in the past 1 month?", 30),
    ("last 2 weeks", 14),
    ("3 days", 3),
    ("500", 90),                                   # capped
    ("any news in my email?", None),
    ("/news", None),
])
def test_parse_lookback(text, days):
    assert parse_lookback(text) == days
