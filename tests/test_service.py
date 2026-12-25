"""Whole conversations: one test per case in section H of the spec, plus the save rules."""

import asyncio

import pytest
from conftest import FakeExtractor, transcript
from sqlalchemy import select

from xisobot.db import Entry, Transaction, User
from xisobot.extract import ExtractionError
from xisobot.stt import SttError, Transcript

U = 777


async def saved(db):
    async with db.session() as s:
        return list(await s.scalars(select(Transaction).order_by(Transaction.id)))


async def voice(service, stt, *results, **kw):
    stt.results = list(results)
    return await service.handle_voice(U, b"OggS", "ogg", "file-1", **kw)


def button(reply, prefix, nth=0):
    return [data for row in reply.buttons for _, data in row if data.startswith(prefix + ":")][nth]


def has(reply, prefix):
    return any(data.startswith(prefix + ":") for row in reply.buttons for _, data in row)


async def press(service, data, user=U):
    return await service.handle_button(user, data)


@pytest.mark.parametrize(
    "text,stt_language,done",
    [
        ("Bugun taksiga 50 ming so'm sarfladim.", "uz", "Xarajatingiz muvaffaqiyatli saqlandi."),
        ("Бугун таксига 50 минг сўм сарфладим.", "uz", "Харажатингиз муваффақиятли сақланди."),
        ("Сегодня потратил 50 тысяч сумов на такси.", "ru", "Ваш расход успешно сохранён."),
        ("Bugun taxi uchun 50 тысяч сум сарфладим.", "uz", "Xarajatingiz muvaffaqiyatli saqlandi."),
    ],
)
async def test_voice_to_saved_transaction(service, stt, db, text, stt_language, done):
    card = await voice(service, stt, transcript(text, stt_language))
    assert "50 000" in card.text and text in card.text
    assert await saved(db) == []  # nothing before Save
    reply, _ = await press(service, button(card, "save"))
    assert done in reply.text
    (x,) = await saved(db)
    assert (x.type, x.amount, x.currency, x.category) == ("expense", 50_000, "UZS", "transport")
    async with db.session() as s:
        entry = await s.get(Entry, x.entry_id)
    assert entry.original_text == text and entry.telegram_file_id == "file-1"


async def test_language_switches_within_one_conversation(service, stt):
    a = await voice(service, stt, transcript("Taksiga 50 ming sarfladim"))
    b = await voice(service, stt, transcript("Потратил 50 тысяч на такси", "ru"))
    c = await voice(service, stt, transcript("Таксига эллик минг сарфладим"))
    assert ["Tekshirib" in a.text, "Проверьте" in b.text, "Текшириб" in c.text] == [True] * 3


async def test_chosen_language_wins_but_all_languages_are_understood(service, stt, db):
    await press(service, "lang:ru")
    card = await voice(service, stt, transcript("Taksiga 50 ming so'm sarfladim"))
    assert "Проверьте" in card.text
    await press(service, button(card, "save"))
    assert (await saved(db))[0].amount == 50_000


async def test_several_transactions_in_one_voice(service, stt, db):
    card = await voice(service, stt, transcript("Mijozdan 3 million oldim, taksiga 50 ming va ovqatga 30 ming sarfladim"))
    reply, _ = await press(service, button(card, "save"))
    assert "3 ta yozuv" in reply.text
    assert [(x.type, x.amount) for x in await saved(db)] == [("income", 3_000_000), ("expense", 50_000), ("expense", 30_000)]


async def test_remove_one_of_several(service, stt, db):
    card = await voice(service, stt, transcript("Taksiga 50 ming, ovqatga 30 ming sarfladim"))
    card, _ = await press(service, button(card, "drop"))
    await press(service, button(card, "save"))
    assert [x.amount for x in await saved(db)] == [30_000]


async def test_background_noise(service, stt, db):
    reply = await voice(service, stt, transcript("Taksiga 50 ming sarfladim", confidence=0.3))
    assert not reply.buttons and "eshita olmadim" in reply.text
    reply = await voice(service, stt, Transcript("", "unknown"))
    assert not reply.buttons
    assert await saved(db) == []


async def test_poorly_heard_message_is_shown_and_confirmed(service, stt, db):
    card = await voice(service, stt, transcript("Taksiga 50 ming sarfladim", confidence=0.52))
    assert not has(card, "save") and "Taksiga" in card.text
    card, _ = await press(service, button(card, "pick"))
    await press(service, button(card, "save"))
    assert [x.amount for x in await saved(db)] == [50_000]


async def test_unclear_amount_word_is_confirmed_by_the_user(service, stt, db):
    card = await voice(service, stt, transcript("Taksiga 50 ming sarfladim", low={"50"}))
    assert not has(card, "save")
    card, _ = await press(service, button(card, "pick"))
    await press(service, button(card, "save"))
    assert [x.amount for x in await saved(db)] == [50_000]


async def test_long_voice(service, stt, db):
    text = "Bugun ko'p ish qildim. " * 100 + "Taksiga 50 ming so'm sarfladim."
    card = await voice(service, stt, transcript(text))
    assert len(card.text) < 4096
    await press(service, button(card, "save"))
    async with db.session() as s:
        assert (await s.scalar(select(Entry))).original_text == text


async def test_too_many_items_still_fits_telegram(service, stt):
    text = ", ".join(f"taksiga {n} ming" for n in range(10, 35)) + " sarfladim"
    card = await voice(service, stt, transcript(text))
    assert has(card, "save") and len(card.text) < 4096
    assert all(len(d.encode()) <= 64 for row in card.buttons for _, d in row)
    text = ", ".join(f"taksiga {n} ming" for n in range(10, 40)) + " sarfladim"
    assert not (await voice(service, stt, transcript(text))).buttons


async def test_wrong_amount_is_corrected_before_saving(service, stt, db):
    card = await voice(service, stt, transcript("Taksiga 15 ming sarfladim"))
    _, notice = await press(service, button(card, "edit"))
    assert "miqdor" in notice
    new = await voice(service, stt, transcript("50 ming so'm"))  # corrected by voice
    old, notice = await press(service, button(card, "save"))  # the old card no longer saves
    assert notice and await saved(db) == []
    assert "50 000" in old.text
    await press(service, button(new, "save"))
    assert [x.amount for x in await saved(db)] == [50_000]


async def test_implausible_amount_is_asked(service, stt, db):
    card = await voice(service, stt, transcript("Taksiga 50 so'm sarfladim"))
    assert not has(card, "save")
    again = await service.handle_text(U, "50")
    assert not has(again, "save")
    card = await service.handle_text(U, "ellik ming")
    await press(service, button(card, "save"))
    assert [x.amount for x in await saved(db)] == [50_000]


async def test_missing_amount_then_new_message(service, db):
    card = await service.handle_text(U, "Bugun taksiga sarfladim")
    assert not has(card, "save")
    assert "Miqdorni" in (await service.handle_text(U, "bilmayman")).text
    card = await service.handle_text(U, "Ovqatga 30 ming sarfladim")  # a new transaction, not the answer
    await press(service, button(card, "save"))
    assert [(x.category, x.amount) for x in await saved(db)] == [("food", 30_000)]


async def test_dollar_answer(service, db):
    card = await service.handle_text(U, "Kitobga taxminan 20 dollar sarfladim")
    assert not has(card, "save")
    card = await service.handle_text(U, "25")
    await press(service, button(card, "save"))
    assert [(x.amount, x.currency) for x in await saved(db)] == [(25, "USD")]


async def test_direction_is_asked(service, db):
    card = await service.handle_text(U, "300 ming oldim")
    assert not has(card, "save")
    card, _ = await press(service, button(card, "type", 1))
    reply, _ = await press(service, button(card, "save"))
    assert "Kirimingiz" in reply.text


async def test_misdetected_language_never_saves_without_confirming_the_amount(service, stt, db):
    card = await voice(service, stt, transcript("Taksiye elli bin", "tur"), transcript("Taksiga ellik ming sarfladim"))
    assert stt.calls[-1][2] is True
    assert not has(card, "save") and has(card, "pick")
    assert await saved(db) == []


async def test_provider_without_confidence(service, stt):
    card = await voice(service, stt, transcript("Taksiga 50 ming sarfladim", confidence=None))
    assert not has(card, "save") and has(card, "pick")


async def test_provider_that_disagrees_with_itself(service, stt):
    heard = transcript("Taksiga 15 ming sarfladim")
    card = await voice(service, stt, Transcript(heard.text, "uz", heard.words, disputed=[(0, len(heard.text))]))
    assert not has(card, "save") and has(card, "pick")


async def test_provider_failure(service, stt, db):
    reply = await voice(service, stt, SttError("down"), telegram_language="ru")
    assert "Сейчас не удалось распознать" in reply.text and await saved(db) == []


async def test_claude_failure_falls_back_to_rules(service, db):
    service.extractor = FakeExtractor(ExtractionError("down"))
    card = await service.handle_text(U, "Taksiga 50 ming sarfladim")
    assert has(card, "save")


async def test_double_press_saves_once(service, db):
    card = await service.handle_text(U, "Taksiga 50 ming sarfladim")
    data = button(card, "save")
    await asyncio.gather(*(press(service, data) for _ in range(4)), return_exceptions=True)
    assert len(await saved(db)) == 1
    _, notice = await press(service, data)
    assert notice and len(await saved(db)) == 1


async def test_cancel(service, db):
    card = await service.handle_text(U, "Taksiga 50 ming sarfladim")
    await press(service, button(card, "cancel"))
    await press(service, button(card, "save"))
    assert await saved(db) == []


async def test_other_people_cannot_use_my_buttons(service, db):
    card = await service.handle_text(U, "Taksiga 50 ming sarfladim")
    reply, _ = await press(service, button(card, "save"), user=999)
    assert reply is None and await saved(db) == []


async def test_language_is_stored(service, db):
    await press(service, "lang:uz-cyrl")
    async with db.session() as s:
        assert (await s.get(User, U)).language == "uz-cyrl"
    with pytest.raises(ValueError):
        await press(service, "lang:xx")
