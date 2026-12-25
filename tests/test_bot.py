"""Real aiogram dispatcher with a recorded Telegram API."""

from datetime import UTC, datetime

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, EditMessageText, GetFile, SendMessage, SetChatMenuButton
from aiogram.types import CallbackQuery, Chat, File, Message, Update, User, Voice
from conftest import TOKEN, transcript

from xisobot.bot import build_router, publish_address
from xisobot.db import User as DbUser

ME = User(id=777, is_bot=False, first_name="Test", language_code="uz")
CHAT = Chat(id=777, type="private")


class Telegram(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent = []

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        if isinstance(method, GetFile):
            return File(file_id=method.file_id, file_unique_id="u", file_path="voice/file_1.oga")
        if isinstance(method, (SendMessage, EditMessageText)):
            return Message(message_id=len(self.sent), date=datetime.now(UTC), chat=CHAT, text=method.text)
        return True

    async def stream_content(self, *args, **kwargs):
        yield b"OggS"

    async def close(self):
        pass

    def last(self, kind):
        return [m for m in self.sent if isinstance(m, kind)][-1]


@pytest.fixture
def telegram(service):
    session = Telegram()
    bot, dispatcher = Bot(TOKEN, session=session), Dispatcher()
    dispatcher.include_router(build_router(service))

    async def feed(chat=CHAT, user=ME, **kw):
        if "data" in kw:
            message = Message(message_id=5, date=datetime.now(UTC), chat=chat, text="card")
            update = Update(update_id=1, callback_query=CallbackQuery(id="1", from_user=user, chat_instance="1", message=message, **kw))
        else:
            update = Update(update_id=1, message=Message(message_id=1, date=datetime.now(UTC), chat=chat, from_user=user, **kw))
        await dispatcher.feed_update(bot, update)

    session.feed = feed
    return session


def voice_message(seconds=4):
    return Voice(file_id="f", file_unique_id="u", duration=seconds, mime_type="audio/ogg", file_size=1000)


async def test_voice_card_and_save(telegram, stt):
    stt.results = [transcript("Taksiga 50 ming so'm sarfladim")]
    await telegram.feed(voice=voice_message())
    assert stt.calls[0][:2] == (b"OggS", "voice.ogg")
    card = telegram.last(SendMessage)
    save = card.reply_markup.inline_keyboard[0][0]
    await telegram.feed(data=save.callback_data)
    assert "muvaffaqiyatli saqlandi" in telegram.last(EditMessageText).text


async def test_too_long_voice_is_not_downloaded(telegram, stt):
    await telegram.feed(voice=voice_message(3600))
    assert "juda uzun" in telegram.last(SendMessage).text and stt.calls == []


async def test_language_menu(telegram):
    await telegram.feed(text="/language")
    labels = [row[0].text for row in telegram.last(SendMessage).reply_markup.inline_keyboard]
    assert labels == ["O‘zbekcha (Lotin)", "Ўзбекча (Кирилл)", "Русский"]
    await telegram.feed(data="lang:ru")
    assert telegram.last(EditMessageText).text == "Язык изменён."


async def test_bad_callback_data(telegram):
    await telegram.feed(data="save:abc")
    assert telegram.last(AnswerCallbackQuery)


async def test_groups_are_ignored(telegram):
    await telegram.feed(chat=Chat(id=-1, type="group"), text="Taksiga 50 ming sarfladim")
    assert telegram.sent == []


async def test_crash_is_reported_to_the_user(telegram, service, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError

    monkeypatch.setattr(service, "handle_text", boom)
    await telegram.feed(text="salom")
    assert "xatolik" in telegram.last(SendMessage).text


async def test_start_asks_for_the_language_only_once(telegram, service):
    service.settings.webapp_url = "https://a.example"
    await telegram.feed(text="/start")
    assert [m.text for m in telegram.sent] == ["Interfeys tilini tanlang:"]
    await telegram.feed(data="lang:ru")
    welcome = telegram.last(SendMessage)
    assert "Отправьте расход" in welcome.text
    assert welcome.reply_markup.inline_keyboard[0][0].web_app.url == "https://a.example"
    telegram.sent.clear()
    await telegram.feed(text="/start")
    assert len(telegram.sent) == 1 and "Отправьте расход" in telegram.sent[0].text
    telegram.sent.clear()
    await telegram.feed(data="lang:uz-latn")  # a later change of language needs no second welcome
    assert not [m for m in telegram.sent if isinstance(m, SendMessage)]


async def test_people_are_remembered(telegram, service, db):
    await service.blocked(777)
    await telegram.feed(text="/stats")
    async with db.session() as s:
        user = await s.get(DbUser, 777)
    assert (user.name, user.username, user.blocked_at) == ("Test", None, None) and user.last_seen_at


async def test_new_address_reaches_every_chat(telegram, service, db):
    service.settings.webapp_url = "https://new.example"
    async with db.session() as s:
        s.add_all([DbUser(id=1, app_message_id=9), DbUser(id=2), DbUser(id=3, blocked_at=datetime.now(UTC))])
    await publish_address(Bot(TOKEN, session=telegram), service, pause=0)
    menus = [m for m in telegram.sent if isinstance(m, SetChatMenuButton)]
    assert {m.chat_id for m in menus} == {None, 1, 2}
    assert {m.menu_button.web_app.url for m in menus} == {"https://new.example"}
    edit = telegram.last(EditMessageReplyMarkup)
    assert (edit.chat_id, edit.message_id) == (1, 9)


async def test_expired_subscription_asks_for_payment(telegram, service, db, stt):
    from datetime import timedelta
    from decimal import Decimal

    from xisobot.billing import get_plan

    x = service.settings
    x.click_service_id, x.click_merchant_id, x.click_secret_key, x.webapp_url = "11", "22", "k", "https://a.example"
    async with db.session() as s:
        s.add(DbUser(id=777, language="uz-latn", created_at=datetime.now(UTC) - timedelta(days=9)))
        p = await get_plan(s)
        p.paid_mode, p.price, p.enabled_at = True, Decimal(30000), datetime.now(UTC) - timedelta(days=5)
    for message in ({"text": "Taksiga 50 ming sarfladim"}, {"voice": voice_message()}, {"text": "/stats"}):
        telegram.sent.clear()
        await telegram.feed(**message)
        answer = telegram.last(SendMessage)
        assert "Obuna muddati tugadi" in answer.text and "30 000 so‘m, 30 kunga" in answer.text.replace("\u00a0", " ")
        pay, app = [row[0] for row in answer.reply_markup.inline_keyboard]
        assert pay.url.startswith("https://my.click.uz/") and app.web_app.url == "https://a.example"
    assert stt.calls == []
    await telegram.feed(text="/start")
    assert "Xarajat yoki daromadingizni" in telegram.last(SendMessage).text


async def test_everything_gets_an_answer(telegram, service, monkeypatch):
    for message in ({"text": "/nimadir"}, {"sticker": {"file_id": "1", "file_unique_id": "1", "type": "regular", "width": 1, "height": 1,
                                                        "is_animated": False, "is_video": False}}):  # fmt: skip
        telegram.sent.clear()
        await telegram.feed(**message)
        assert "faqat matn va ovozli" in telegram.last(SendMessage).text
    await telegram.feed(text="/help")
    assert "Xarajat yoki daromadingizni" in telegram.last(SendMessage).text

    async def broken(*args):
        raise RuntimeError("no database")

    monkeypatch.setattr(service, "handle_button", broken)
    await telegram.feed(data="save:1:1")
    assert telegram.last(AnswerCallbackQuery).show_alert


async def test_a_long_card_fits_into_a_message(telegram):
    await telegram.feed(text=", ".join(f"juda uzun nomli mahsulot va yana nimadir {n} uchun 1{n:02} ming so'm berdim" for n in range(25)))
    assert len(telegram.last(SendMessage).text) <= 4096
