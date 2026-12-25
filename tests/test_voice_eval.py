import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("voice_eval", ROOT / "scripts" / "voice_eval.py")
voice_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice_eval)


def item(amount, type_="expense"):
    return {"type": type_, "amount": amount}


@pytest.mark.parametrize(
    "case,items,verdict",
    [
        ({"expect": [["expense", 50000]]}, [item("50000")], "ok"),
        ({"expect": [["expense", 50000]]}, [item("15000")], "WRONG"),
        ({"expect": [["expense", 50000]]}, [item("50000", "income")], "WRONG"),
        ({"expect": [["expense", 50000]]}, [item(None)], "asked"),
        ({"expect": [["expense", 50000]]}, [], "missed"),
        ({"expect": [["expense", 50000]], "may_ask": True}, [], "ok"),
        ({"expect": [["expense", 50000]], "may_ask": True}, [item("15000")], "WRONG"),
        ({"expect": "ask"}, [item("50000")], "WRONG"),
        ({"expect": "ask"}, [item(None)], "ok"),
        ({"expect": []}, [], "ok"),
        ({"expect": []}, [item("50000")], "WRONG"),
    ],
)
def test_judge(case, items, verdict):
    assert voice_eval.judge(case, items) == verdict


async def test_scripts_are_readable_by_the_offline_extractor(service):
    """The sentences people will read aloud must themselves be understood."""
    from sqlalchemy import select

    from xisobot.db import Entry

    for n, case in enumerate(json.loads((ROOT / "tests/voice/cases.json").read_text("utf-8")), 1):
        if case["group"] in ("Unclear audio", "Long message"):
            continue
        await service.handle_text(n, case["say"].split(" (")[0])
        async with service.db.session() as s:
            entry = await s.scalar(select(Entry).where(Entry.user_id == n))
        assert voice_eval.judge(case | {"may_ask": False}, entry.items) == "ok", case["id"]
