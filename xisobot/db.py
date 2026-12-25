from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Connection, ForeignKey, Numeric, String, Text, UniqueConstraint, event, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import DateTime, Integer

BigId = BigInteger().with_variant(Integer, "sqlite")


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # Telegram user id
    language: Mapped[str | None] = mapped_column(String(8))  # chosen interface language
    last_language: Mapped[str | None] = mapped_column(String(8))  # language of the latest message
    # The draft item whose amount the user was asked to type.
    awaiting_entry_id: Mapped[int | None] = mapped_column(BigInteger)
    awaiting_item: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    name: Mapped[str | None] = mapped_column(Text)
    username: Mapped[str | None] = mapped_column(String(64))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the user blocked the bot
    paid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # end of the paid subscription
    app_message_id: Mapped[int | None] = mapped_column(BigInteger)  # latest message with a Web App button


class Entry(Base):
    """One message from the user, with the draft transactions read from it."""

    __tablename__ = "entries"

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    source: Mapped[str] = mapped_column(String(8))  # voice or text
    telegram_file_id: Mapped[str | None] = mapped_column(Text)
    original_text: Mapped[str] = mapped_column(Text)
    normalized_text: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(8))
    mixed: Mapped[bool]
    stt_provider: Mapped[str | None] = mapped_column(String(64))
    stt_confidence: Mapped[float | None]
    items: Mapped[list] = mapped_column(JSON)
    leftovers: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending, confirmed, cancelled
    version: Mapped[int] = mapped_column(default=1)  # grows with every change to items
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("entry_id", "position"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"))
    position: Mapped[int]
    type: Mapped[str] = mapped_column(String(8))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3))
    category: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    counterparty: Mapped[str | None] = mapped_column(Text)
    occurred_on: Mapped[date] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    entry: Mapped[Entry] = relationship(lazy="raise")


class Plan(Base):
    """The subscription's terms: one row, changed in the admin site."""

    __tablename__ = "plan"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    paid_mode: Mapped[bool] = mapped_column(default=False)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))  # UZS
    period_days: Mapped[int] = mapped_column(default=30)
    trial_days: Mapped[int] = mapped_column(default=3)
    demo: Mapped[bool | None]  # show the payment screen as a demo until Click is connected; empty means yes
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # when paid mode was first switched on


class Payment(Base):
    """An order for one period of the subscription, or days that the owner added by hand."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))  # UZS, the price when the order was made
    days: Mapped[int]
    method: Mapped[str] = mapped_column(String(10))  # click, manual
    status: Mapped[str] = mapped_column(String(10), index=True)  # created, prepared, paid, cancelled
    click_trans_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Broadcast(Base):
    """A message to many subscribers. The admin site writes it, the bot sends it."""

    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    photo: Mapped[str | None] = mapped_column(String(100))  # file name in the media folder
    photo_file_id: Mapped[str | None] = mapped_column(Text)  # Telegram's copy, after the first upload
    button_text: Mapped[str | None] = mapped_column(String(64))
    button_url: Mapped[str | None] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(String(10))  # all, uz-latn, uz-cyrl, ru, test
    test_user_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)  # draft, queued, sending, done, stopped
    send_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # empty: at once
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Delivery(Base):
    """One subscriber of one broadcast, so that a restart neither repeats nor skips anyone."""

    __tablename__ = "deliveries"
    __table_args__ = (UniqueConstraint("broadcast_id", "user_id"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10), default="waiting")  # waiting, sending, sent, blocked, failed
    error: Mapped[str | None] = mapped_column(Text)


def _set_up_sqlite(connection, _) -> None:
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=20000")  # the admin site writes to the same file
    connection.execute("PRAGMA journal_mode=WAL")


def _add_new_columns(connection: Connection) -> None:
    """create_all only makes missing tables. Columns added later are all nullable, so add them in place."""
    schema = inspect(connection)
    for table in Base.metadata.sorted_tables:
        present = {c["name"] for c in schema.get_columns(table.name)}
        for column in table.columns:
            if column.name not in present:
                kind = column.type.compile(connection.dialect)
                connection.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}"))


class Database:
    def __init__(self, url: str):
        self.engine = create_async_engine(url)
        if url.startswith("sqlite"):
            event.listen(self.engine.sync_engine, "connect", _set_up_sqlite)
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def create_tables(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(_add_new_columns)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """A session that commits on success and rolls back on error."""
        async with self._sessions() as s, s.begin():
            yield s

    async def close(self) -> None:
        await self.engine.dispose()


async def get_user(s: AsyncSession, user_id: int) -> User:
    user = await s.get(User, user_id)
    if user is None:
        user = User(id=user_id)
        s.add(user)
        await s.flush()
    return user
