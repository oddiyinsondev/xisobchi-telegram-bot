"""Local speech recognition that takes memory only while people speak.

The model lives in a process of its own (stt_worker.py). It starts with a voice message and ends after some quiet minutes.
If the computer is short of memory, that process fails and the bot, the Web App and the admin site go on.
"""

import asyncio
import contextlib
import json
import logging
import struct
import sys
from collections import deque

from .audio import to_pcm
from .language import RU, UNKNOWN, detect
from .stt import SttError, Transcript, Word

log = logging.getLogger(__name__)


class LocalVoice:
    name = "gigaam/multilingual_v2_rnnt"
    formats = frozenset({"ogg", "opus", "oga", "mp3", "m4a", "wav", "flac", "aac", "webm", "aiff"})

    def __init__(self, idle: float = 600, command: tuple[str, ...] = (sys.executable, "-m", "xisobot.stt_worker")):
        self._idle = idle  # seconds without voice after which the memory is given back; 0: never
        self._command = command
        self._process: asyncio.subprocess.Process | None = None
        self._errors: asyncio.Task | None = None
        self._last_lines: deque[str] = deque(maxlen=15)
        self._timer: asyncio.TimerHandle | None = None
        self._lock = asyncio.Lock()

    async def transcribe(self, audio: bytes, filename: str, force_uzbek: bool = False) -> Transcript:
        pcm = await to_pcm(audio)
        async with self._lock:
            if self._timer:
                self._timer.cancel()
            try:
                answer = await self._ask(pcm)
            except BaseException:
                await self.close()  # the next message starts with a fresh process
                raise
            if self._idle:
                self._timer = asyncio.get_running_loop().call_later(self._idle, self._rest)
        text = answer["text"]
        found = detect(text).lang
        # A message of digits alone has no language to be wrong about.
        known = force_uzbek or found != UNKNOWN or not any(c.isalpha() for c in text)
        words = [Word(*w) for w in answer["words"]]
        return Transcript(text, "ru" if found == RU else "uz" if known else UNKNOWN, words, [tuple(x) for x in answer["disputed"]])

    async def _ask(self, pcm: bytes) -> dict:
        try:
            if self._process is None or self._process.returncode is not None:
                await self._start()
            self._process.stdin.write(struct.pack(">I", len(pcm)) + pcm)
            await self._process.stdin.drain()
            return await self._read(600)
        except TimeoutError:
            raise SttError("the speech model does not answer") from None
        except (OSError, asyncio.IncompleteReadError):
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.gather(self._process.wait(), self._errors), 5)
            code = self._process.returncode
            raise SttError("\n".join([f"the speech model stopped, code {code}", *self._last_lines])) from None

    async def _start(self) -> None:
        await self.close()
        log.info("loading the speech model")
        pipe = asyncio.subprocess.PIPE
        self._process = await asyncio.create_subprocess_exec(*self._command, stdin=pipe, stdout=pipe, stderr=pipe)
        self._last_lines.clear()
        self._errors = asyncio.create_task(self._keep_lines(self._process.stderr))
        await self._read(3600)  # long, because the very first time it downloads the model
        log.info("the speech model is loaded")

    async def _read(self, timeout: float) -> dict:
        async with asyncio.timeout(timeout):
            size = struct.unpack(">I", await self._process.stdout.readexactly(4))[0]
            answer = json.loads(await self._process.stdout.readexactly(size))
        if "error" in answer:
            raise SttError(answer["error"])
        return answer

    async def _keep_lines(self, pipe: asyncio.StreamReader) -> None:
        while chunk := await pipe.read(65536):
            self._last_lines.extend(chunk.decode(errors="replace").splitlines())

    def _rest(self) -> None:
        if not self._lock.locked() and self._process and self._process.returncode is None:
            log.info("the speech model rests, its memory is free again")
            self._process.kill()

    async def close(self) -> None:
        if self._timer:
            self._timer.cancel()
        process, self._process = self._process, None
        if process is None:
            return
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
        await process.wait()
        if self._errors:
            await self._errors
