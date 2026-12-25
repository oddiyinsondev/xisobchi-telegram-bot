import json
from datetime import date
from decimal import Decimal as D

import pytest
from aiohttp import web

from xisobot.extract import ClaudeExtractor, ExtractionError, Proposal, RuleExtractor, verify

TODAY = date(2026, 12, 22)


async def read(text, doubtful=()):
    return verify(text, await RuleExtractor().extract(text, TODAY), TODAY, doubtful)


def core(i):
    return i.type, i.amount, i.currency, i.category, i.occurred_on


async def test_same_transaction_in_all_three_languages():
    results = [
        await read(text)
        for text in (
            "Bugun taksiga 50 ming so'm sarfladim.",
            "Бугун таксига 50 минг сўм сарфладим.",
            "Сегодня потратил 50 тысяч сумов на такси.",
            "Bugun taxi uchun 50 тысяч сум сарфладим.",
        )
    ]
    for items, leftovers in results:
        assert [core(i) for i in items] == [("expense", D(50_000), "UZS", "transport", TODAY)]
        assert leftovers == []


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Сегодня DATA markazidan 3 million so'm oldim.", [("income", 3_000_000)]),
        ("ArdentSoft uchun 500 ming so‘m расход bo‘ldi.", [("expense", 500_000)]),
        ("Бугун овқатга 60 минг сўм кетди.", [("expense", 60_000)]),
        ("Taksiga 50 ming, ovqatga 30 ming sarfladim", [("expense", 50_000), ("expense", 30_000)]),
        ("Mijozdan 3 million oldim, taksiga 50 ming sarfladim", [("income", 3_000_000), ("expense", 50_000)]),
        ("Получил зарплату 5 миллионов и заплатил за квартиру 2 миллиона", [("income", 5_000_000), ("expense", 2_000_000)]),
        ("Кеча бозорга 200 минг, дорига эллик минг кетди", [("expense", 200_000), ("expense", 50_000)]),
    ],
)
async def test_rules(text, expected):
    items, _ = await read(text)
    assert [(i.type, i.amount) for i in items] == expected


async def test_counterparty_and_date():
    (item,), _ = await read("Kecha ArdentSoft uchun 500 ming to'ladim")
    assert (item.counterparty, item.occurred_on) == ("ArdentSoft", date(2026, 12, 21))


async def test_no_transaction_in_small_talk():
    assert await read("Salom, ishlar qalay?") == ([], [])


async def test_direction_is_not_guessed():
    (item,), _ = await read("300 ming oldim")
    assert item.type is None and item.amount == 300_000


async def test_missing_amount():
    (item,), _ = await read("Bugun taksiga sarfladim")
    assert item.amount is None and item.problem == "missing"


def proposal(amount, quote, **kw):
    return Proposal(**{
        "type": "expense", "amount_quote": quote, "amount": amount, "currency": "UZS", "category": "food",
        "description": "x", "counterparty": None, "occurred_on": None, **kw,
    })  # fmt: skip


@pytest.mark.parametrize(
    "text,amount,quote,candidates",
    [
        ("ovqatga 50 ming ketdi", "500000", "50 ming", [50_000, 500_000]),  # wrong number of zeros
        ("ovqatga 150 ming ketdi", "50000", "50 ming", [150_000, 50_000]),  # dropped a digit
        ("ovqatga pul ketdi", "50000", "50 ming", [50_000]),  # invented
        ("3 ta non 4 mingdan oldim", "12000", "4 mingdan", [4_000, 12_000]),  # calculated
        ("ovqatga 50 so'm ketdi", "50", "50 so'm", [50_000, 50]),  # not plausible as spoken
        ("ovqatga 50 ming ketdi", None, "50 ming", [50_000]),  # model unsure
        ("ovqatga 50 ming ketdi", "NaN", "50 ming", [50_000]),
        ("ovqatga 50 ming ketdi", "-50000", "50 ming", [50_000]),
    ],
)
def test_wrong_model_amount_is_never_accepted(text, amount, quote, candidates):
    (item,), _ = verify(text, [proposal(amount, quote)], TODAY)
    assert item.amount is None and not item.ready
    assert item.candidates == [D(c) for c in candidates]


def test_one_amount_is_not_used_twice():
    items, _ = verify("taksi va ovqatga 50 ming", [proposal("50000", "50 ming")] * 2, TODAY)
    assert [i.amount for i in items] == [50_000, None]


def test_skipped_amount_is_reported():
    items, leftovers = verify("taksiga 50 ming, nonga 5 ming", [proposal("50000", "50 ming")], TODAY)
    assert items[0].ready and [m.text for m in leftovers] == ["5 ming"]


def test_poorly_heard_amount_needs_the_user():
    text = "ovqatga 50 ming ketdi"
    (item,), _ = verify(text, [proposal("50000", "50 ming")], TODAY, [(8, 10)])
    assert item.problem == "unheard" and item.candidates == [50_000]
    (item,), _ = verify(text, [proposal("50000", "50 ming")], TODAY, [(0, 7)])  # only "ovqatga" was unclear
    assert item.ready


def test_currency_comes_from_the_transcript():
    (item,), _ = verify("100 dollar oldim", [proposal("100", "100 dollar", currency="UZS")], TODAY)
    assert (item.amount, item.currency) == (100, "USD")


# --- Claude client, against a local stand-in for the API ---------------------------------------


@pytest.fixture
async def claude(unused_tcp_port):
    state = {"requests": []}

    async def messages(request):
        state["requests"].append((dict(request.headers), await request.json()))
        if state.get("status", 200) != 200:
            return web.json_response({"type": "error", "error": {"type": "api_error", "message": "x"}}, status=state["status"])
        return web.json_response({
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": state["text"]}], "stop_reason": state.get("stop", "end_turn"),
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
        })  # fmt: skip

    app = web.Application()
    app.router.add_post("/v1/messages", messages)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", unused_tcp_port).start()
    import anthropic

    client = anthropic.AsyncAnthropic(api_key="k", base_url=f"http://127.0.0.1:{unused_tcp_port}", max_retries=0)
    state["extractor"] = ClaudeExtractor("k", "claude-opus-5-6", "medium", client)
    yield state
    await client.close()
    await runner.cleanup()


async def test_claude_request_and_answer(claude):
    claude["text"] = json.dumps({"transactions": [proposal("50000", "50 ming").model_dump()]})
    got = await claude["extractor"].extract("ovqatga 50 ming", TODAY)
    assert got[0].amount == "50000"
    headers, body = claude["requests"][0]
    assert "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    assert body["fallbacks"] == "default" and body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "2026-12-22" in body["messages"][0]["content"] and "ovqatga 50 ming" in body["messages"][0]["content"]


@pytest.mark.parametrize(
    "state",
    [
        {"text": "", "status": 500},
        {"text": '{"transactions": [', "stop": "max_tokens"},
        {"text": '{"transactions": []}', "stop": "refusal"},
        {"text": '{"transactions": []}', "stop": "schema_enforcement_failed"},
    ],
)
async def test_claude_failures_are_reported(claude, state):
    claude.update(state)
    with pytest.raises(ExtractionError):
        await claude["extractor"].extract("ovqatga 50 ming", TODAY)


FRIDAY = date(2026, 12, 25)


@pytest.mark.parametrize(
    ("text", "kind", "amount", "category"),
    [
        ("Bugun 3 mln oylik oldim", "income", 3_000_000, "salary"),
        ("5000000 oylik oldim", "income", 5_000_000, "salary"),
        ("3 oylik kurs 900 ming", "expense", 900_000, "education"),
        ("Dadam menga 200 ming berdi", "income", 200_000, "other"),
        ("Dadam 200 ming berdi", "unclear", 200_000, "other"),  # to whom?
        ("Ijaraga 2 mln berdim", "expense", 2_000_000, "home"),
        ("Mijoz 700 ming to'ladi", "income", 700_000, "sales"),
        ("Do'stim 200 ming qaytardi", "income", 200_000, "other"),
        ("Do'stimga 100 ming qaytardim", "expense", 100_000, "other"),
        ("dorixonadan 50 ming dori oldim", "expense", 50_000, "health"),
        ("maktabdan 2 mln oldim", "unclear", 2_000_000, "education"),
        ("taksiga 30 ming tushdi", "unclear", 30_000, "transport"),
        ("Kartaga 1 mln tushdi", "income", 1_000_000, "other"),
        ("Bolalarga 2 ta shim oldim 180 ming", "expense", 180_000, "clothes"),
        ("choy 5 ming", "expense", 5_000, "food"),
        ("obed 35k", "expense", 35_000, "food"),
        ("prixod 2 mln", "income", 2_000_000, "other"),
        ("чай 5 минг", "expense", 5_000, "food"),
    ],
)
async def test_everyday_sentences(text, kind, amount, category):
    [p] = await RuleExtractor().extract(text, FRIDAY)
    assert (p.type, D(p.amount), p.category) == (kind, amount, category)


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("5-dekabrda 40 ming kitobga", date(2026, 12, 5)),
        ("5 декабря купил куртку за 400 тысяч", date(2026, 12, 5)),
        ("5-декабрда 40 минг китобга", date(2026, 12, 5)),
        ("31-dekabr 20 ming taksi", date(2025, 12, 31)),  # never in the future
        ("31-noyabr 20 ming taksi", FRIDAY),  # no such day
        ("5-yanvargacha ijaraga 100 ming to'ladim", FRIDAY),
        ("dushanba kuni 40 ming non", date(2026, 12, 21)),
        ("yakshanba kuni bozorga 90 ming", date(2026, 12, 20)),
        ("в среду такси 30 тысяч", date(2026, 12, 23)),
        ("juma kuni 30 ming taksi", FRIDAY),
        ("may oyida 30 ming taksi", FRIDAY),
        ("kecha 30 ming taksi", date(2026, 12, 24)),
    ],
)
async def test_named_days(text, day):
    [p] = await RuleExtractor().extract(text, FRIDAY)
    assert p.occurred_on == day.isoformat()
