"""A temporary public https address for the Web App, for testing. Uses a free Cloudflare quick tunnel.

The address is new on every start and has no uptime guarantee. For production, set WEBAPP_URL instead.
"""

import asyncio
import contextlib
import logging
import re
from collections.abc import Awaitable, Callable

import httpx

log = logging.getLogger(__name__)
_URL = re.compile(rb"https://[a-z0-9-]+\.trycloudflare\.com")


class Tunnel:
    def __init__(self, program: str, port: int):
        self._command = (program, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}")
        self._process: asyncio.subprocess.Process | None = None
        self._drain: asyncio.Task | None = None
        self.url = ""

    async def open(self, timeout: float = 45) -> str:
        """Start cloudflared and return the public address."""
        self._process = await asyncio.create_subprocess_exec(
            *self._command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
        try:
            self.url = await asyncio.wait_for(self._find_url(), timeout)
        except BaseException:
            await self.close()
            raise
        self._drain = asyncio.create_task(self._read_rest())  # a full pipe would block cloudflared
        return self.url

    async def keep_open(self, changed: Callable[[str], Awaitable[None]], every: float = 20, failures: int = 3) -> None:
        """Watch the address and get a new one when it stops working. `changed` gets each new address."""
        failed = 0.0
        while True:
            if self.running and failed < failures:
                await asyncio.sleep(every)
                problem = await self._problem()
                failed = failed + problem if problem else 0
                continue
            if self.url:
                log.warning("the Web App address stopped working, opening a new one")
            await self.close()
            try:
                url = await self.open()
            except (OSError, RuntimeError, TimeoutError) as e:
                log.error("no public address for the Web App: %s", e)
                await asyncio.sleep(every)
                continue
            failed = 0.0
            log.info("Web App address: %s", url)
            await changed(url)

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def _problem(self) -> float:
        """0: it works. 1: Cloudflare says that the tunnel is gone. In between: this computer can't reach it.

        The last one may be only this computer's DNS, which remembers for minutes that a new name didn't exist yet,
        while the address works for everyone else. So it takes much longer to count as a failure.
        """
        async with httpx.AsyncClient(timeout=10) as client:
            try:
                return float((await client.get(self.url)).status_code >= 500)
            except httpx.HTTPError:
                try:
                    await client.get("https://api.telegram.org")
                except httpx.HTTPError:
                    return 0  # offline: says nothing about the address
                return 0.2

    async def _find_url(self) -> str:
        async for line in self._process.stderr:
            found = _URL.search(line)
            if found and b"api.trycloudflare.com" not in line:
                return found.group().decode()
        raise RuntimeError("cloudflared stopped without giving an address")

    async def _read_rest(self) -> None:
        async for line in self._process.stderr:
            if b" ERR " in line:
                log.warning("cloudflared: %s", line.decode(errors="replace").strip()[:300])

    async def close(self) -> None:
        if self._drain:
            self._drain.cancel()
        if self.running:
            with contextlib.suppress(ProcessLookupError):
                self._process.terminate()
            await self._process.wait()
