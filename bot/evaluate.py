"""Score the mail classifier against labelled cases (needs an LLM key/login; costs a few cents).

  uv run python -m bot.evaluate                      # configured provider/model
  uv run python -m bot.evaluate --models gpt-5,gpt-5-mini,gpt-4o-mini   # compare OpenAI models
  LLM_PROVIDER=claude uv run python -m bot.evaluate
  uv run python -m bot.evaluate --cases path.json    # your own file (same format)

Cases: evals/mail_cases.json. Each has from/subject/body/calendar_invite and `expect`
(a category, or null when the email must be ignored). Precision matters most: a false alert is
worse than a missed email. Add your real mistakes to the file and re-run before changing prompts.
"""
import asyncio
import json
import sys
from pathlib import Path

from bot.config import EMAIL_MIN_CONFIDENCE, LLM_PROVIDER
from bot.mailcheck import runner
from bot.mailcheck.imap import Mail
from bot.mailcheck.errors import MailCheckError
from bot.mailcheck.runner import classify_mails


async def score(path: Path) -> int:
    cases = json.loads(path.read_text())
    mails = [
        Mail(message_id=c["id"], sender=c["from"], subject=c["subject"], received_at="",
             body=c["body"], calendar_invite=c.get("calendar_invite", False))
        for c in cases
    ]
    got = {r["message_id"]: r for r in await classify_mails(mails, "")}

    tp = fp = fn = cat_ok = 0
    problems = []
    for c in cases:
        r, want = got.get(c["id"]), c["expect"]
        if want and r:
            tp += 1
            if r["category"] == want:
                cat_ok += 1
            else:
                problems.append(f"  ~ {c['id']} wrong category: got {r['category']}, want {want} | {c['subject'][:55]}")
        elif want and not r:
            fn += 1
            problems.append(f"  - {c['id']} MISSED ({want}) | {c['subject'][:60]}")
        elif r and not want:
            fp += 1
            problems.append(f"  + {c['id']} FALSE ALERT as {r['category']} (conf {r.get('confidence')}) | {c['subject'][:50]}")

    model = runner.OPENAI_MODEL if LLM_PROVIDER == "openai" else "claude"
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    print(f"provider={LLM_PROVIDER} model={model} min_confidence={EMAIL_MIN_CONFIDENCE} cases={len(cases)}")
    print(f"precision {precision:.0%} ({tp}/{tp + fp})   recall {recall:.0%} ({tp}/{tp + fn})   "
          f"category correct {cat_ok}/{tp}   false alerts {fp}")
    if LLM_PROVIDER == "openai":
        u = runner.USAGE
        print(f"tokens: {u['prompt']} in / {u['completion']} out (includes reasoning tokens)")
    print("\n".join(problems) or "  no mistakes")
    return 1 if fp else 0


async def main(path: Path, models: list) -> int:
    code = 0
    for m in models or [None]:
        if m:
            runner.OPENAI_MODEL = m
        runner.USAGE.update(prompt=0, completion=0)
        try:
            code |= await score(path)
        except MailCheckError as e:  # e.g. model not available for this key: keep comparing the others
            print(f"model={runner.OPENAI_MODEL}: FAILED: {e}")
            code = 1
        print()
    return code


if __name__ == "__main__":
    args = sys.argv[1:]
    file = Path(args[args.index("--cases") + 1]) if "--cases" in args else Path("evals/mail_cases.json")
    models = args[args.index("--models") + 1].split(",") if "--models" in args else []
    raise SystemExit(asyncio.run(main(file, models)))
