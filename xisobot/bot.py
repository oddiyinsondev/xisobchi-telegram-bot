"""Telegram side: receive messages, download audio, show cards."""

import asyncio
import logging
from pathlib import PurePosixPath

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import KICKED, MEMBER, ChatMemberUpdatedFilter, Command, CommandStart
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from aiogram.utils.chat_action import ChatActionSender
from sqlalchemy import select

from .db import User
from .i18n import t
from .service import Reply, Service

log = logging.getLogger(__name__)
MAX_DOWNLOAD = 20 * 1024 * 1024  # Bot API limit


def keyboard(reply: Reply) -> InlineKeyboardMarkup | None:
    if not reply.buttons:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=data) for label, data in row] for row in reply.buttons]
    )


def app_keyboard(url: str, lang: str) -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(text="📊 " + t("open_app", lang), web_app=WebAppInfo(url=url))
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def build_router(service: Service) -> Router:
    router = Router()
    # Private chats only: in a group, everyone could see and press the buttons of one person's draft.
    router.message.filter(F.chat.type == "private")
    allowed = set(service.settings.allowed_user_ids)
    if allowed:
        router.message.filter(F.from_user.id.in_(allowed))
        router.callback_query.filter(F.from_user.id.in_(allowed))

    async def send(message: Message, reply: Reply) -> None:
        await message.answer(reply.text, reply_markup=keyboard(reply))

    async def send_with_app(message: Message, reply: Reply) -> None:
        """Add a button that opens the Web App, when it has a public address."""
        user, url = message.from_user, service.settings.webapp_url
        if not url:
            await message.answer(reply.text)
            return
        lang = await service.user_language(user.id, user.language_code)
        sent = await message.answer(reply.text, reply_markup=app_keyboard(url, lang))
        await service.app_message(user.id, sent.message_id)

    async def remember(handler, event: Message | CallbackQuery, data: dict):
        user = event.from_user
        await service.seen(user.id, user.full_name, user.username)
        return await handler(event, data)

    router.message.middleware(remember)
    router.callback_query.middleware(remember)

    @router.my_chat_member(F.chat.type == "private", ChatMemberUpdatedFilter(MEMBER >> KICKED))
    async def left(event: ChatMemberUpdated) -> None:
        await service.blocked(event.from_user.id)

    async def locked(message: Message) -> bool:
        """Ask for the payment instead of answering, when the subscription is over."""
        user, url = message.from_user, service.settings.webapp_url
        text = await service.payment_due(user.id, user.language_code)
        if text is None:
            return False
        lang = await service.user_language(user.id, user.language_code)
        rows = []
        if pay := await service.billing.pay_url(user.id):
            rows.append([InlineKeyboardButton(text="💳 " + t("pay_click", lang), url=pay)])
        if url:
            rows += app_keyboard(url, lang).inline_keyboard
        sent = await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)
        if url and not pay:  # the only kind of keyboard that a change of address can redraw
            await service.app_message(user.id, sent.message_id)
        return True

    async def welcome(query: CallbackQuery) -> None:
        user, url = query.from_user, service.settings.webapp_url
        reply = await service.start(user.id, user.language_code)
        lang = await service.user_language(user.id, user.language_code)
        sent = await query.message.answer(reply.text, reply_markup=app_keyboard(url, lang) if url else None)
        if url:
            await service.app_message(user.id, sent.message_id)

    @router.message(CommandStart())
    async def start(message: Message) -> None:
        user = message.from_user
        if await service.registered(user.id):
            await send_with_app(message, await service.start(user.id, user.language_code))
        else:
            await send(message, await service.language_menu(user.id, user.language_code))

    @router.message(Command("help"))
    async def help_(message: Message) -> None:
        await send_with_app(message, await service.start(message.from_user.id, message.from_user.language_code))

    @router.message(Command("stats"))
    async def stats(message: Message) -> None:
        if await locked(message):
            return
        await send_with_app(message, await service.stats(message.from_user.id, message.from_user.language_code))

    @router.message(Command("language"))
    async def language(message: Message) -> None:
        await send(message, await service.language_menu(message.from_user.id, message.from_user.language_code))

    @router.message(F.voice | F.audio | F.document.mime_type.startswith("audio/"))
    async def voice(message: Message, bot: Bot) -> None:
        if await locked(message):
            return
        user = message.from_user
        media = message.voice or message.audio or message.document
        lang = await service.user_language(user.id, user.language_code)
        limit = service.settings.max_voice_seconds
        if (getattr(media, "duration", None) or 0) > limit:
            await message.answer(t("too_long", lang, n=limit // 60))
            return
        if (media.file_size or 0) > MAX_DOWNLOAD:
            await message.answer(t("too_big", lang))
            return
        async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
            file = await bot.get_file(media.file_id)
            audio = await bot.download_file(file.file_path)
            extension = "ogg" if message.voice else PurePosixPath(file.file_path or "").suffix
            reply = await service.handle_voice(user.id, audio.read(), extension, media.file_id, user.language_code)
        await send(message, reply)

    @router.message(F.text & ~F.text.startswith("/"))
    async def text(message: Message, bot: Bot) -> None:
        if await locked(message):
            return
        async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
            reply = await service.handle_text(message.from_user.id, message.text, message.from_user.language_code)
        await send(message, reply)

    @router.message(F.text | F.photo | F.video | F.video_note | F.sticker | F.animation | F.document | F.contact | F.location)
    async def other(message: Message) -> None:
        """An unknown command, or something that the bot can't read. Without an answer it would seem broken."""
        user = message.from_user
        await message.answer(t("only_text_or_voice", await service.user_language(user.id, user.language_code)))

    @router.callback_query(F.data)
    async def button(query: CallbackQuery) -> None:
        choosing = query.data.startswith("lang:") and not await service.registered(query.from_user.id)
        try:
            reply, notice = await service.handle_button(query.from_user.id, query.data)
        except (ValueError, IndexError):  # malformed data; ours is always well formed
            log.warning("bad callback data: %r", query.data)
            await query.answer()
            return
        await query.answer(notice)
        if reply and isinstance(query.message, Message):
            try:
                await query.message.edit_text(reply.text, reply_markup=keyboard(reply))
            except TelegramBadRequest as e:
                if "not modified" not in str(e):
                    raise
            if choosing:  # a new user: now that the language is known, explain how to use the bot
                await welcome(query)
        elif notice and query.data.startswith("edit:") and isinstance(query.message, Message):
            await query.message.answer(notice)

    @router.error()
    async def failed(event) -> bool:
        log.exception("update failed", exc_info=event.exception)
        message = event.update.message
        if message and message.from_user:
            lang = await service.user_language(message.from_user.id, message.from_user.language_code)
            await message.answer(t("service_error", lang))
        elif query := event.update.callback_query:  # otherwise the button goes on spinning
            lang = await service.user_language(query.from_user.id, query.from_user.language_code)
            await query.answer(t("button_error", lang), show_alert=True)
        return True

    return router


async def publish_address(bot: Bot, service: Service, pause: float = 0.05) -> None:
    """Point every button that opens the Web App to its present address.

    Telegram apps keep the general menu button for a while, so each chat also gets its own. The latest message with
    a Web App button is updated too; buttons in older messages keep the address they were sent with.
    """
    url = service.settings.webapp_url

    async def call(request) -> None:
        for _ in range(3):
            try:
                await request()
                return
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)

    def menu(lang: str) -> MenuButtonWebApp:
        return MenuButtonWebApp(text=t("open_app", lang), web_app=WebAppInfo(url=url))

    await call(lambda: bot.set_chat_menu_button(menu_button=menu("uz-latn")))
    async with service.db.session() as s:
        users = (await s.scalars(select(User).where(User.blocked_at.is_(None)).order_by(User.last_seen_at.desc()))).all()
    for user in users:
        lang = service._lang(user)
        requests = [lambda: bot.set_chat_menu_button(chat_id=user.id, menu_button=menu(lang))]
        if user.app_message_id:
            markup = app_keyboard(url, lang)
            requests.append(lambda: bot.edit_message_reply_markup(chat_id=user.id, message_id=user.app_message_id, reply_markup=markup))
        for request in requests:
            try:
                await call(request)
            except TelegramForbiddenError:
                await service.blocked(user.id)
                break
            except TelegramAPIError as e:  # for example, the user deleted the message
                log.info("button not updated: %s", e)
            await asyncio.sleep(pause)


async def run_bot(bot: Bot, service: Service) -> None:
    service.billing.return_url = f"https://t.me/{(await bot.me()).username}"
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(service))
    for code, lang in ((None, "uz-latn"), ("uz", "uz-latn"), ("ru", "ru")):
        commands = [
            BotCommand(command="stats", description=t("statistics", lang)),
            BotCommand(command="language", description=t("interface_language", lang)),
        ]
        await bot.set_my_commands(commands, language_code=code)
    await dispatcher.start_polling(bot, handle_signals=False)
