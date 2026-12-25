"""Run the bot and the Web App in one process: python -m xisobot"""

import asyncio
import importlib.util
import logging
import sys
from collections.abc import Coroutine
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import IO

import uvicorn
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from .admin import create_admin
from .bot import publish_address, run_bot
from .broadcast import Broadcaster
from .config import Settings
from .db import Database
from .extract import ClaudeExtractor, RuleExtractor
from .service import Service
from .stt import ElevenLabs, SpeechToText
from .stt_process import LocalVoice
from .tunnel import Tunnel
from .web.app import create_app

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

log = logging.getLogger("xisobot")
STOP = Path("stop-request")  # stop-xisobot.vbs creates it; there is no window to close


def create_stt(settings: Settings) -> SpeechToText | None:
    provider = settings.stt_provider
    if provider == "auto":
        local = importlib.util.find_spec("gigaam") is not None
        provider = "elevenlabs" if settings.elevenlabs_api_key else "gigaam" if local else "off"
    log.info("speech recognition: %s", provider)
    if provider == "elevenlabs":
        return ElevenLabs(settings.elevenlabs_api_key, settings.stt_model, settings.stt_base_url)
    if provider == "gigaam":
        return LocalVoice(settings.voice_idle_minutes * 60)
    return None


def start_logging(file: str) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if file:
        handlers.append(RotatingFileHandler(file, maxBytes=2_000_000, backupCount=3, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line for every check of the address


def only_copy(path: str = "xisobot.lock") -> IO | None:
    """Hold a lock until the process ends. None: another copy has it, perhaps one that is still loading."""
    file = open(path, "w")  # noqa: SIM115 (stays open on purpose)
    try:
        if sys.platform == "win32":
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return None
    return file


async def stop_requested() -> None:
    while not STOP.exists():
        await asyncio.sleep(1)
    log.info("stopped on request")


def serve(app, host: str, port: int) -> Coroutine:
    config = uvicorn.Config(app, host=host, port=port, log_config=None, access_log=False, lifespan="off")
    return uvicorn.Server(config).serve()


async def main() -> None:
    """Returns after a request to stop; anything that goes wrong raises, and the start script starts again."""
    lock = only_copy()
    if lock is None:
        print("Another copy is running.")
        return
    settings = Settings()
    start_logging(settings.log_file)
    STOP.unlink(missing_ok=True)
    db = Database(settings.database_url)
    await db.create_tables()

    if settings.anthropic_api_key:
        extractor = ClaudeExtractor(settings.anthropic_api_key, settings.llm_model, settings.llm_effort)
    else:
        log.warning("ANTHROPIC_API_KEY is not set: using the simple offline extractor")
        extractor = RuleExtractor()
    stt = create_stt(settings)

    service = Service(db, settings, extractor, stt)
    service.today()  # fail now, not at the first message, if the time zone is unknown
    bot = Bot(settings.bot_token)

    async def notify_paid(user_id: int) -> None:
        try:
            await bot.send_message(user_id, await service.payment_thanks(user_id))
        except TelegramAPIError as e:  # the payment itself is saved already
            log.warning("no confirmation sent: %s", e)

    jobs = [serve(create_app(service, notify_paid), settings.web_host, settings.web_port), run_bot(bot, service)]
    jobs += [Broadcaster(bot, service).run(), stop_requested()]
    if settings.admin_port:
        admin = await asyncio.to_thread(create_admin, settings)
        jobs.append(serve(admin, settings.admin_host, settings.admin_port))
        log.info("Admin site: http://%s:%s", settings.admin_host, settings.admin_port)

    async def new_address(url: str) -> None:
        settings.webapp_url = url
        try:
            await publish_address(bot, service)
        except TelegramAPIError as e:
            log.error("the bot's buttons were not updated: %s", e)

    tunnel = None
    if settings.cloudflared:
        tunnel = Tunnel(settings.cloudflared, settings.web_port)
        jobs.append(tunnel.keep_open(new_address))
    elif settings.webapp_url:
        publishing = asyncio.create_task(new_address(settings.webapp_url))  # noqa: F841 (keeps a reference)
    tasks = [asyncio.create_task(job) for job in jobs]
    try:
        # If one part stops, stop the others too, so that the process manager restarts everything.
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await bot.session.close()
        if tunnel:
            await tunnel.close()
        if stt:
            await stt.close()
        await db.close()
        STOP.unlink(missing_ok=True)
        lock.close()


if __name__ == "__main__":
    asyncio.run(main())
