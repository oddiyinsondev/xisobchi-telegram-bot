from datetime import UTC, datetime, timedelta

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from conftest import TOKEN
from sqlalchemy import create_engine, select, text
from test_bot import Telegram

from xisobot.broadcast import Broadcaster
from xisobot.db import Broadcast, Database, Delivery, User


class Picky(Telegram):
    """Fails for chosen users, once each when the error is temporary."""

    def __init__(self):
        super().__init__()
        self.errors = {}

    async def make_request(self, bot, method, timeout=None):
        if error := self.errors.get(method.chat_id):
            if isinstance(error, (TelegramRetryAfter, TelegramNetworkError)):
                del self.errors[method.chat_id]
            raise error
        return await super().make_request(bot, method, timeout)


@pytest.fixture
async def people(db):
    async with db.session() as s:
        s.add_all(User(id=i, language="ru" if i % 2 else "uz-latn") for i in range(1, 31))
        s.add(User(id=99, language="ru", blocked_at=datetime.now(UTC)))


@pytest.fixture
def telegram():
    return Picky()


@pytest.fixture
def sender(service, telegram, people):
    return Broadcaster(Bot(TOKEN, session=telegram), service, pause=0)


async def queue(db, **kw):
    async with db.session() as s:
        b = Broadcast(**{"text": "Aksiya", "audience": "all", "status": "queued"} | kw)
        s.add(b)
        await s.flush()
        return b.id


async def results(db, broadcast_id):
    async with db.session() as s:
        rows = (await s.scalars(select(Delivery).where(Delivery.broadcast_id == broadcast_id))).all()
        return (await s.get(Broadcast, broadcast_id)).status, {d.user_id: d.status for d in rows}


async def test_everyone_gets_it_once(db, sender, telegram):
    n = await queue(db, button_text="Ochish", button_url="https://example.uz")
    await sender.send_due()
    await sender.send_due()
    assert sorted(m.chat_id for m in telegram.sent) == list(range(1, 31))
    assert telegram.sent[0].reply_markup.inline_keyboard[0][0].url == "https://example.uz"
    status, people = await results(db, n)
    assert status == "done" and set(people.values()) == {"sent"} and 99 not in people


async def test_audience_and_time(db, sender, telegram):
    await queue(db, status="draft")
    later = await queue(db, send_at=datetime.now(UTC) + timedelta(hours=1))
    await queue(db, audience="ru")
    await queue(db, audience="test", test_user_id=4)
    await sender.send_due()
    assert sorted(m.chat_id for m in telegram.sent) == sorted([*range(1, 31, 2), 4])
    assert await results(db, later) == ("queued", {})


async def test_problems_are_recorded(db, sender, telegram):
    telegram.errors = {
        1: TelegramForbiddenError(method=None, message="bot was blocked by the user"),
        2: TelegramBadRequest(method=None, message="chat not found"),
        3: TelegramRetryAfter(method=None, message="slow down", retry_after=0),
    }
    n = await queue(db)
    await sender.send_due()
    status, people = await results(db, n)
    assert (status, people[1], people[2], people[3]) == ("done", "blocked", "failed", "sent")
    async with db.session() as s:
        assert (await s.get(User, 1)).blocked_at


async def test_lost_connection_continues_later_without_repeats(db, sender, telegram):
    telegram.errors = {5: TelegramNetworkError(method=None, message="offline")}
    n = await queue(db)
    with pytest.raises(TelegramNetworkError):
        await sender.send_due()
    await sender.send_due()
    status, people = await results(db, n)
    ids = [m.chat_id for m in telegram.sent]
    assert status == "done" and len(ids) == len(set(ids)) == 29 and people[5] == "failed"


async def test_interrupted_message_is_not_sent_again(db, sender, telegram):
    n = await queue(db, status="sending")
    async with db.session() as s:
        s.add_all([Delivery(broadcast_id=n, user_id=1, status="sending"), Delivery(broadcast_id=n, user_id=2, status="waiting")])
    await sender.recover()
    await sender.send_due()
    assert [m.chat_id for m in telegram.sent] == [2]
    assert await results(db, n) == ("done", {1: "failed", 2: "sent"})


async def test_stopped_broadcast_sends_nothing(db, sender, telegram):
    n = await queue(db, status="stopped")
    async with db.session() as s:
        s.add(Delivery(broadcast_id=n, user_id=1))
    await sender.send_due()
    assert telegram.sent == []


async def test_old_database_gets_the_new_columns(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as c:
        c.execute(text(
            "CREATE TABLE users (id BIGINT PRIMARY KEY, language VARCHAR(8), last_language VARCHAR(8), "
            "awaiting_entry_id BIGINT, awaiting_item INTEGER, created_at DATETIME NOT NULL)"
        ))  # fmt: skip
        c.execute(text("INSERT INTO users (id, language, created_at) VALUES (7, 'ru', '2026-12-22 05:00:00.000000')"))
    db = Database(f"sqlite+aiosqlite:///{tmp_path}/old.db")
    await db.create_tables()
    await db.create_tables()
    async with db.session() as s:
        user = await s.get(User, 7)
        assert user.language == "ru" and user.blocked_at is None
    await db.close()
