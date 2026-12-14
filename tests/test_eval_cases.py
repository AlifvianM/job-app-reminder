import json
from pathlib import Path

from bot.mailcheck.runner import CATEGORIES

CASES = json.loads((Path(__file__).parent.parent / "evals" / "mail_cases.json").read_text())


def test_cases_are_well_formed_and_balanced():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))
    for c in CASES:
        assert {"id", "from", "subject", "body", "expect"} <= set(c)
        assert c["expect"] is None or c["expect"] in CATEGORIES
    assert any(c["expect"] is None for c in CASES) and any(c["expect"] for c in CASES)
