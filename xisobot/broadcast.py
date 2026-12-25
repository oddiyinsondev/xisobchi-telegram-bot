"""Send the messages that the admin site queued."""

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import insert, literal, or_, select, update

from .db import Broadcast, Database, Delivery, User
from .service import Service

log = logging.getLogger(__name__)
BATCH = 20
PAUSE = 0.05  # Telegram allows about 30 messages a second to different people


def audience(name: str, test_user_id: int | None = None):
    """The condition that selects the subscribers of a broadcast. The admin site counts them the same way."""
    if name == "test":
        return User.id == test_user_id
    reachable = User.blocked_at.is_(None)
    if name == "all":
        return reachable
    if name in ("uz-latn", "uz-cyrl", "ru"):
        return reachable & (User.language == name)
    raise ValueError(name)


class Broadcaster:
    def __init__(self, bot: Bot, service: Service, pause: float = PAUSE):
        self.bot = bot
        self.service = service
        self.db: Database = service.db
        self.media = Path(service.settings.media_dir)
        self.pause = pause

    async def run(self, every: float = 3) -> None:
        await self.recover()
        while True:
            try:
                await self.send_due()
            except Exception:  # keep the bot alive; the next round continues where this one stopped
                log.exception("broadcast interrupted")
            await asyncio.sleep(every)

    async def recover(self) -> None:
        """After a crash nobody knows whether these arrived. Report them instead of sending an advert twice."""
        async with self.db.session() as s:
            await s.execute(update(Delivery).where(Delivery.status == "sending").values(status="failed", error="interrupted"))

    async def send_due(self) -> None:
        now = datetime.now(UTC)
        async with self.db.session() as s:
            due = or_(Broadcast.send_at.is_(None), Broadcast.send_at <= now)
            waiting = (await s.scalars(select(Broadcast).where(Broadcast.status == "queued", due).order_by(Broadcast.id))).all()
            for b in waiting:
                started = await s.execute(
                    update(Broadcast).where(Broadcast.id == b.id, Broadcast.status == "queued").values(status="sending", started_at=now)
                )
                if started.rowcount:
                    people = select(literal(b.id), User.id, literal("waiting")).where(audience(b.audience, b.test_user_id))
                    await s.execute(insert(Delivery).from_select(["broadcast_id", "user_id", "status"], people))
            active = (await s.scalars(select(Broadcast.id).where(Broadcast.status == "sending").order_by(Broadcast.id))).all()
        for broadcast_id in active:
            while await self._batch(broadcast_id):
                pass

    async def _batch(self, broadcast_id: int) -> bool:
        """Send to the next few people. False when the broadcast is over or was stopped."""
        async with self.db.session() as s:
            b = await s.get(Broadcast, broadcast_id)
            if b.status != "sending":
                return False
            query = select(Delivery).where(Delivery.broadcast_id == b.id, Delivery.status == "waiting").order_by(Delivery.id).limit(BATCH)
            deliveries = (await s.scalars(query)).all()
            for d in deliveries:
                d.status = "sending"
            if not deliveries:
                b.status, b.finished_at = "done", datetime.now(UTC)
                return False
        for n, d in enumerate(deliveries):
            try:
                status, error = await self._send(b, d.user_id)
            except TelegramNetworkError:  # no connection: give the rest back and try again later
                await self._put_back([x.id for x in deliveries[n:]])
                raise
            async with self.db.session() as s:
                await s.execute(update(Delivery).where(Delivery.id == d.id).values(status=status, error=error))
            if status == "blocked":
                await self.service.blocked(d.user_id)
            await asyncio.sleep(self.pause)
        return True

    async def _put_back(self, ids: list[int]) -> None:
        async with self.db.session() as s:
            # The first one may have arrived before the connection broke.
            await s.execute(update(Delivery).where(Delivery.id == ids[0]).values(status="failed", error="no connection"))
            await s.execute(update(Delivery).where(Delivery.id.in_(ids[1:])).values(status="waiting"))

    async def _send(self, b: Broadcast, user_id: int) -> tuple[str, str | None]:
        markup = None
        if b.button_text and b.button_url:
            markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=b.button_text, url=b.button_url)]])
        while True:
            try:
                if b.photo:
                    photo = b.photo_file_id or FSInputFile(self.media / b.photo)
                    sent = await self.bot.send_photo(user_id, photo, caption=b.text or None, reply_markup=markup)
                    if not b.photo_file_id and sent.photo:
                        b.photo_file_id = sent.photo[-1].file_id
                        async with self.db.session() as s:
                            await s.execute(update(Broadcast).where(Broadcast.id == b.id).values(photo_file_id=b.photo_file_id))
                else:
                    await self.bot.send_message(user_id, b.text, reply_markup=markup)
                return "sent", None
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except TelegramForbiddenError as e:
                return "blocked", e.message
            except TelegramNetworkError:
                raise
            except (TelegramAPIError, OSError) as e:
                return "failed", str(e)[:500]
