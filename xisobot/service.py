"""The conversation, independent of Telegram: message in, card with buttons out.

Safety rules kept here:
- nothing becomes a Transaction until the user presses Save;
- Save is offered only when every item has a direction and an amount that was verified or chosen;
- buttons carry the draft version, so an old card can't save content the user isn't looking at.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from .amounts import find_amounts, format_number, normalize_text, parse_amount_reply
from .audio import AudioError, to_ogg
from .billing import Billing
from .config import Settings
from .db import Database, Entry, Transaction, User, get_user
from .extract import ExtractionError, Extractor, Item, RuleExtractor, verify
from .i18n import LANGUAGE_NAMES, t
from .language import LANGS, UNKNOWN, UZ_LATN, detect
from .stats import currencies, summary
from .stt import SpeechToText, SttError, Transcript

log = logging.getLogger(__name__)

MAX_ITEMS = 25
MAX_MESSAGE = 4096  # what Telegram accepts
MAX_HEARD_CHARS = 800  # the card shows this much; the database keeps the full text

Buttons = list[list[tuple[str, str]]]  # rows of (label, callback data)


@dataclass
class Reply:
    text: str
    buttons: Buttons = field(default_factory=list)


class Service:
    def __init__(self, db: Database, settings: Settings, extractor: Extractor, stt: SpeechToText | None):
        self.db = db
        self.settings = settings
        self.extractor = extractor
        self.stt = stt
        self._fallback = RuleExtractor()
        self.billing = Billing(db, settings)

    # --- language -----------------------------------------------------------------------------

    @staticmethod
    def _lang(user: User, telegram_language: str | None = None) -> str:
        """The chosen interface language, else the language of the latest message."""
        guess = "ru" if (telegram_language or "").startswith("ru") else UZ_LATN
        return user.language or user.last_language or guess

    async def user_language(self, user_id: int, telegram_language: str | None = None) -> str:
        async with self.db.session() as s:
            return self._lang(await get_user(s, user_id), telegram_language)

    async def start(self, user_id: int, telegram_language: str | None) -> Reply:
        return Reply(t("start", await self.user_language(user_id, telegram_language)))

    async def registered(self, user_id: int) -> bool:
        """Whether the user has already chosen a language."""
        async with self.db.session() as s:
            return (await get_user(s, user_id)).language is not None

    async def seen(self, user_id: int, name: str, username: str | None) -> None:
        """Remember who wrote and when. Someone who writes has not blocked the bot."""
        async with self.db.session() as s:
            user = await get_user(s, user_id)
            user.name, user.username, user.last_seen_at, user.blocked_at = name, username, datetime.now(UTC), None

    async def blocked(self, user_id: int) -> None:
        async with self.db.session() as s:
            (await get_user(s, user_id)).blocked_at = datetime.now(UTC)

    async def app_message(self, user_id: int, message_id: int) -> None:
        async with self.db.session() as s:
            (await get_user(s, user_id)).app_message_id = message_id

    async def language_menu(self, user_id: int, telegram_language: str | None = None) -> Reply:
        lang = await self.user_language(user_id, telegram_language)
        return Reply(t("choose_language", lang), [[(name, f"lang:{code}")] for code, name in LANGUAGE_NAMES.items()])

    async def set_language(self, user_id: int, lang: str) -> None:
        if lang not in LANGS:
            raise ValueError(lang)
        async with self.db.session() as s:
            (await get_user(s, user_id)).language = lang

    # --- subscription -------------------------------------------------------------------------

    async def payment_due(self, user_id: int, telegram_language: str | None = None) -> str | None:
        """What to say instead of an answer when the subscription is over; None while it lasts."""
        access, plan = await self.billing.access(user_id)
        if access.allowed:
            return None
        lang = await self.user_language(user_id, telegram_language)
        price = _money(plan.price, "UZS", lang)
        return f"🔒 {t('expired', lang)}\n\n{t('price_line', lang, price=price, n=plan.period_days)}\n{t('data_kept', lang)}"

    async def payment_thanks(self, user_id: int) -> str:
        access, _ = await self.billing.access(user_id)
        until = access.until.astimezone(ZoneInfo(self.settings.timezone)).date() if access.until else self.today()
        return f"✅ {t('paid_thanks', await self.user_language(user_id), date=_day(until))}"

    # --- statistics ---------------------------------------------------------------------------

    def today(self) -> date:
        return datetime.now(ZoneInfo(self.settings.timezone)).date()

    async def stats(self, user_id: int, telegram_language: str | None = None) -> Reply:
        """This month in a few lines, for every currency in use."""
        lang = await self.user_language(user_id, telegram_language)
        today = self.today()
        month = t("months", lang).split(",")[today.month - 1]
        lines = [f"📊 {month.capitalize()} {today.year}"]
        async with self.db.session() as s:
            for currency in await currencies(s, user_id):
                x = await summary(s, user_id, currency, "month", today)
                spent, got = x["totals"]["expense"], x["totals"]["income"]
                if not spent and not got:
                    continue
                lines += [
                    "",
                    f"🔴 {t('expense', lang)}: {_money(spent, currency, lang)}",
                    f"🟢 {t('income', lang)}: {_money(got, currency, lang)}",
                    f"{t('balance', lang)}: {_money(got - spent, currency, lang)}",
                ]
                if top := x["categories"]["expense"][:5]:
                    lines += ["", f"{t('by_category', lang)}:"]
                    lines += [
                        f"• {t('cat_' + c['category'], lang)}: {_money(c['total'], currency, lang)} ({c['total'] / spent:.0%})" for c in top
                    ]
        if len(lines) == 1:
            lines += ["", t("no_records_period", lang), t("empty_hint", lang)]
        return Reply("\n".join(lines))

    # --- messages -----------------------------------------------------------------------------

    async def handle_voice(
        self, user_id: int, audio: bytes, extension: str, file_id: str | None = None, telegram_language: str | None = None
    ) -> Reply:
        lang = await self.user_language(user_id, telegram_language)
        if self.stt is None:
            return Reply(t("voice_off", lang))
        extension = extension.lower().lstrip(".")
        forced = False
        try:
            if extension not in self.stt.formats:
                audio, extension = await to_ogg(audio), "ogg"
            heard = await self.stt.transcribe(audio, f"voice.{extension}")
            if heard.text and heard.language not in ("uz", "ru"):
                # Uzbek is sometimes taken for Turkish, Kazakh or Azerbaijani. Try once as Uzbek,
                # and then have the user confirm every amount.
                heard, forced = await self.stt.transcribe(audio, f"voice.{extension}", force_uzbek=True), True
        except AudioError as e:
            log.warning("audio conversion failed: %s", e)
            return Reply(t("unclear_audio", lang))
        except SttError as e:
            log.error("speech recognition failed: %s", e)
            return Reply(t("voice_failed", lang))

        confidence = heard.confidence
        # Only numbers go to the log, never what was said.
        log.info("voice heard: %d characters, language %s, confidence %s", len(heard.text), heard.language, confidence and round(confidence, 2))
        if not heard.text or (confidence is not None and confidence < self.settings.hopeless_confidence):
            log.info("voice refused as unclear")
            return Reply(t("unclear_audio", lang))
        # A poorly heard message is shown, but the user confirms every amount in it. The same goes for a provider that gives no
        # confidence: nothing vouches for the amounts.
        if forced or confidence is None or confidence < self.settings.min_transcript_confidence:
            doubtful = [(0, len(heard.text))]
        else:
            doubtful = heard.low_confidence_spans(self.settings.min_word_confidence)
        return await self._ingest(user_id, heard.text, "voice", telegram_language, doubtful, heard, file_id)

    async def handle_text(self, user_id: int, text: str, telegram_language: str | None = None) -> Reply:
        return await self._ingest(user_id, text.strip(), "text", telegram_language)

    async def _ingest(
        self,
        user_id: int,
        text: str,
        source: str,
        telegram_language: str | None,
        doubtful: Sequence[tuple[int, int]] = (),
        heard: Transcript | None = None,
        file_id: str | None = None,
    ) -> Reply:
        found = detect(text)
        async with self.db.session() as s:
            user = await get_user(s, user_id)
            if found.lang != UNKNOWN:
                user.last_language = found.lang
            lang = self._lang(user, telegram_language)
            answered = await self._amount_reply(s, user, text, doubtful, lang)
            if answered:
                return answered

        today = self.today()
        try:
            proposals = await self.extractor.extract(text, today)
        except ExtractionError as e:
            log.error("extraction failed, using offline rules: %s", e)
            proposals = await self._fallback.extract(text, today)
        if not proposals:
            log.info("no transaction found in a %s message", source)
            return Reply(f"{t('nothing_found', lang)}\n\n{t('heard', lang)}: “{_clip(text)}”")
        if len(proposals) > MAX_ITEMS:
            return Reply(t("too_many", lang, n=MAX_ITEMS))
        items, leftovers = verify(text, proposals, today, doubtful)

        async with self.db.session() as s:
            entry = Entry(
                user_id=user_id,
                source=source,
                telegram_file_id=file_id,
                original_text=text,
                normalized_text=normalize_text(text),
                language=found.lang,
                mixed=found.mixed,
                stt_provider=self.stt.name if heard and self.stt else None,
                stt_confidence=heard.confidence if heard else None,
                items=[i.model_dump(mode="json") for i in items],
                leftovers=[m.text for m in leftovers],
                status="pending",
                version=1,
            )
            s.add(entry)
            await s.flush()
            user = await get_user(s, user_id)
            return self._card(entry, items, user, lang)

    async def _amount_reply(
        self, s: AsyncSession, user: User, text: str, doubtful: Sequence[tuple[int, int]], lang: str
    ) -> Reply | None:
        """Use the message as the amount the bot asked for, if it is an amount and nothing else."""
        if user.awaiting_entry_id is None or user.awaiting_item is None:
            return None
        entry = await s.get(Entry, user.awaiting_entry_id)
        if entry is None or entry.status != "pending":
            user.awaiting_entry_id = user.awaiting_item = None
            return None
        items, index = _items(entry), user.awaiting_item
        item = items[index]
        m = parse_amount_reply(text, item.currency)
        if m is None:
            if find_amounts(text) or len(text.split()) > 3:
                user.awaiting_entry_id = user.awaiting_item = None  # a new transaction, not an answer
                return None
            return Reply(t("amount_again", lang))
        if m.currency:
            item.currency = m.currency
        if m.clear and not doubtful:
            item.amount, item.problem, item.candidates = m.value, None, []
        else:
            item.amount, item.problem = None, m.reason or "unheard"
            item.candidates = [m.value] if m.clear else m.candidates
        if not await self._store(s, entry, items):
            return Reply(t("outdated", lang))
        return self._card(entry, items, user, lang)

    # --- buttons ------------------------------------------------------------------------------

    async def handle_button(self, user_id: int, data: str) -> tuple[Reply | None, str | None]:
        """Return the new content for the card (None: leave it) and a short notice."""
        action, _, rest = data.partition(":")
        if action == "lang":
            await self.set_language(user_id, rest)
            return Reply(t("language_saved", rest)), None
        entry_id, version, *args = (int(x) for x in rest.split(":"))
        async with self.db.session() as s:
            user = await get_user(s, user_id)
            lang = self._lang(user)
            entry = await s.get(Entry, entry_id)
            if entry is None or entry.user_id != user_id or entry.status != "pending":
                return None, t("already_done", lang)
            items = _items(entry)
            if entry.version != version:
                return self._card(entry, items, user, lang), t("outdated", lang)

            if action == "save":
                return await self._save(s, entry, items, user, lang)
            if action == "cancel":
                if not await self._close(s, entry, "cancelled"):
                    return None, t("already_done", lang)
                user.awaiting_entry_id = user.awaiting_item = None
                return Reply(t("cancelled", lang)), None

            item = items[args[0]]
            if action == "edit":
                user.awaiting_entry_id, user.awaiting_item = entry.id, args[0]
                return None, t("ask_amount", lang, n=args[0] + 1)
            if action == "type":
                item.type = "income" if args[1] else "expense"
            elif action == "pick":
                item.amount, item.problem, item.candidates = item.candidates[args[1]], None, []
            elif action == "drop" and len(items) > 1:
                items.pop(args[0])
            else:
                return None, None
            if not await self._store(s, entry, items):
                return None, t("outdated", lang)
            return self._card(entry, items, user, lang), None

    async def _save(
        self, s: AsyncSession, entry: Entry, items: list[Item], user: User, lang: str
    ) -> tuple[Reply | None, str | None]:
        if not all(i.ready for i in items):
            return self._card(entry, items, user, lang), t("amount_unknown", lang)
        if not await self._close(s, entry, "confirmed"):
            return None, t("already_done", lang)
        for n, i in enumerate(items):
            s.add(
                Transaction(
                    user_id=user.id, entry_id=entry.id, position=n, type=i.type, amount=i.amount, currency=i.currency,
                    category=i.category, description=i.description, counterparty=i.counterparty, occurred_on=i.occurred_on,
                )
            )  # fmt: skip
        user.awaiting_entry_id = user.awaiting_item = None
        done = t("saved_many", lang, n=len(items)) if len(items) > 1 else t(f"saved_{items[0].type}", lang)
        return Reply(f"✅ {done}\n\n" + "\n".join(_line(n, i, lang) for n, i in enumerate(items))), None

    @staticmethod
    async def _store(s: AsyncSession, entry: Entry, items: list[Item]) -> bool:
        """Write changed items, unless another tap changed the draft first."""
        dumped = [i.model_dump(mode="json") for i in items]
        r = await s.execute(
            update(Entry)
            .where(Entry.id == entry.id, Entry.version == entry.version, Entry.status == "pending")
            .values(items=dumped, version=entry.version + 1)
            .execution_options(synchronize_session=False)
        )
        await s.refresh(entry)
        return r.rowcount == 1

    @staticmethod
    async def _close(s: AsyncSession, entry: Entry, status: str) -> bool:
        """Close the draft exactly once, even if the button is pressed twice at the same moment."""
        r = await s.execute(
            update(Entry)
            .where(Entry.id == entry.id, Entry.version == entry.version, Entry.status == "pending")
            .values(status=status)
            .execution_options(synchronize_session=False)
        )
        return r.rowcount == 1

    # --- card ---------------------------------------------------------------------------------

    @staticmethod
    def _card(entry: Entry, items: list[Item], user: User, lang: str) -> Reply:
        """Show the draft, and ask about the first thing that is still open."""
        key = f"{entry.id}:{entry.version}"
        open_index = next((n for n, i in enumerate(items) if not i.ready), None)
        lines = [t("check", lang), ""] if open_index is None else []
        lines += [_line(n, i, lang) for n, i in enumerate(items)]
        if entry.leftovers:
            lines += ["", t("leftover", lang, x=_clip(", ".join(entry.leftovers), 200))]
        room = MAX_MESSAGE - 300 - len("\n".join(lines))  # 300: the question below
        lines += ["", f"{t('heard', lang)}: “{_clip(entry.original_text, max(0, min(MAX_HEARD_CHARS, room)))}”"]
        buttons: Buttons = []
        user.awaiting_entry_id = user.awaiting_item = None

        if open_index is not None:
            item, n = items[open_index], open_index
            if item.type is None:
                lines += ["", "❓ " + t("ask_type", lang, n=n + 1)]
                buttons.append([(t("expense", lang), f"type:{key}:{n}:0"), (t("income", lang), f"type:{key}:{n}:1")])
            else:
                lines += ["", "❓ " + t("ask_amount", lang, n=n + 1)]
                user.awaiting_entry_id, user.awaiting_item = entry.id, n
                if item.candidates:
                    buttons.append([(_money(c, item.currency, lang), f"pick:{key}:{n}:{k}") for k, c in enumerate(item.candidates)])
            if len(items) > 1:
                buttons.append([(f"{t('remove', lang)} {n + 1}", f"drop:{key}:{n}")])
        else:
            buttons.append([(t("save", lang), f"save:{key}")])
            for n in range(len(items)):
                suffix = f" {n + 1}" if len(items) > 1 else ""
                row = [(t("edit_amount", lang) + suffix, f"edit:{key}:{n}")]
                if len(items) > 1:
                    row.append((t("remove", lang) + suffix, f"drop:{key}:{n}"))
                buttons.append(row)
        buttons.append([(t("cancel", lang), f"cancel:{key}")])
        return Reply("\n".join(lines), buttons)


def _items(entry: Entry) -> list[Item]:
    return [Item.model_validate(i) for i in entry.items]


def _clip(text: str, limit: int = MAX_HEARD_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def _money(value: Decimal, currency: str, lang: str) -> str:
    return f"{format_number(value)} {t(f'cur_{currency}', lang)}"


def _line(n: int, i: Item, lang: str) -> str:
    kind = {"expense": "🔴 ", "income": "🟢 "}.get(i.type or "", "❔ ") + t(i.type or "type_unknown", lang)
    amount = _money(i.amount, i.currency, lang) if i.amount is not None else f"⚠️ {t('amount_unknown', lang)}"
    details = " · ".join(filter(None, [t(f"cat_{i.category}", lang), i.description[:40], (i.counterparty or "")[:30], _day(i.occurred_on)]))
    return f"{n + 1}. {kind}: {amount}\n    {details}"


def _day(d: date) -> str:
    return d.strftime("%d.%m.%Y")
