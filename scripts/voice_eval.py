"""Run real voice recordings through the real speech and AI services, and decide if it is safe to go live.

    python scripts/voice_eval.py recordings/

Put one audio file per case of tests/voice/cases.json in the folder, named by its id (uz-1.ogg, ru-2.m4a).
More than one speaker: uz-1.anna.ogg, uz-1.timur.ogg. This spends a little API credit and uses no production data.
Exit code 0 means every case passed.
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).parents[1]))

from xisobot.__main__ import create_stt
from xisobot.config import Settings
from xisobot.db import Database, Entry
from xisobot.extract import ClaudeExtractor, RuleExtractor
from xisobot.service import Service

CASES = Path(__file__).parents[1] / "tests" / "voice" / "cases.json"


def judge(case: dict, items: list[dict]) -> str:
    """ok, asked (safe, but the user has to help), missed, or WRONG (Save offered with wrong content)."""
    ready = bool(items) and all(i["type"] and i["amount"] is not None for i in items)
    got = [[i["type"], float(i["amount"])] for i in items] if ready else None
    want = case["expect"]
    if want == "ask":
        return "WRONG" if ready else "ok"
    if ready:
        return "ok" if got == want else "WRONG"
    if not want:
        return "ok"
    asked = "asked" if items else "missed"
    return "ok" if case.get("may_ask") else asked


async def main(folder: Path) -> int:
    settings = Settings()
    stt = create_stt(settings)
    if stt is None:
        sys.exit("No speech recognition: set ELEVENLABS_API_KEY in .env, or pip install \".[local-voice]\".")
    if settings.anthropic_api_key:
        extractor = ClaudeExtractor(settings.anthropic_api_key, settings.llm_model, settings.llm_effort)
    else:
        print("ANTHROPIC_API_KEY is not set: testing with the offline extractor.\n")
        extractor = RuleExtractor()
    results: list[tuple[str, str]] = []
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(f"sqlite+aiosqlite:///{tmp}/eval.db")
        await db.create_tables()
        service = Service(db, settings, extractor, stt)
        for case in json.loads(CASES.read_text("utf-8")):
            files = sorted(f for f in folder.iterdir() if f.name.split(".")[0] == case["id"])
            if not files:
                results.append((case["group"], "no file"))
                print(f"{'no file':8} {case['id']}")
            for n, file in enumerate(files):
                user = len(results) + 1  # a new user each time, so that cases don't affect each other
                reply = await service.handle_voice(user, file.read_bytes(), file.suffix, file.name)
                async with db.session() as s:
                    entry = await s.scalar(select(Entry).where(Entry.user_id == user))
                verdict = judge(case, entry.items if entry else [])
                results.append((case["group"], verdict))
                confidence = f"{entry.stt_confidence:.2f}" if entry and entry.stt_confidence is not None else "-"
                print(f"{verdict:8} {file.name}  confidence {confidence}")
                print(f"         heard: {entry.original_text if entry else reply.text.splitlines()[0]}")
        await db.close()
        await stt.close()

    print()
    for group in dict.fromkeys(g for g, _ in results):
        verdicts = [v for g, v in results if g == group]
        print(f"{verdicts.count('ok')}/{len(verdicts)}  {group}")
    wrong = sum(v == "WRONG" for _, v in results)
    passed = all(v == "ok" for _, v in results)
    print(f"\nWrong content offered for saving: {wrong}")
    print("READY for production" if passed else "NOT READY: see the lines above that are not ok")
    return 0 if passed else 1


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(Path(sys.argv[1]))))
