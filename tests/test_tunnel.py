import asyncio
import sys

import httpx
import pytest

from xisobot.tunnel import Tunnel


def fake(tmp_path, body):
    script = tmp_path / "cloudflared"
    script.write_text(f"#!{sys.executable}\nimport sys, time\n{body}\n")
    script.chmod(0o755)
    return Tunnel(str(script), 8080)


@pytest.mark.skipif(sys.platform == "win32", reason="uses a script as a program")
async def test_address_is_read(tmp_path):
    tunnel = fake(tmp_path, 'print("INF |  https://some-words-here.trycloudflare.com  |", file=sys.stderr, flush=True); time.sleep(60)')
    assert await tunnel.open() == "https://some-words-here.trycloudflare.com"
    await tunnel.close()


@pytest.mark.skipif(sys.platform == "win32", reason="uses a script as a program")
async def test_failure_is_reported(tmp_path):
    with pytest.raises(RuntimeError):
        await fake(tmp_path, 'print("ERR no network", file=sys.stderr)').open()


@pytest.mark.skipif(sys.platform == "win32", reason="uses a script as a program")
@pytest.mark.parametrize("dies", [True, False])
async def test_a_dead_address_is_replaced(tmp_path, monkeypatch, dies):
    body = f'''
import os
n = len(os.listdir({str(tmp_path / "runs")!r})); open({str(tmp_path / "runs")!r} + f"/{{n}}", "w").close()
print(f"https://address-{{n}}.trycloudflare.com", file=sys.stderr, flush=True)
if n or not {dies}: time.sleep(60)
'''
    (tmp_path / "runs").mkdir()
    tunnel = fake(tmp_path, body)
    seen, second = [], asyncio.Event()

    async def changed(url):
        seen.append(url)
        if len(seen) == 2:
            second.set()

    async def problem():
        return float("address-0" in tunnel.url)

    monkeypatch.setattr(tunnel, "_problem", problem)
    task = asyncio.create_task(tunnel.keep_open(changed, every=0.05))
    await asyncio.wait_for(second.wait(), 10)
    await asyncio.sleep(0.4)
    task.cancel()
    await tunnel.close()
    assert seen == ["https://address-0.trycloudflare.com", "https://address-1.trycloudflare.com"]


async def test_offline_says_nothing_about_the_address(respx_mock):
    tunnel = Tunnel("x", 1)
    tunnel.url = "https://a.trycloudflare.com"
    page, telegram = respx_mock.get(tunnel.url), respx_mock.get("https://api.telegram.org")
    page.respond(200)
    assert await tunnel._problem() == 0
    page.respond(530)
    assert await tunnel._problem() == 1
    page.mock(side_effect=httpx.ConnectError)
    telegram.respond(200)
    assert 0 < await tunnel._problem() < 0.5
    telegram.mock(side_effect=httpx.ConnectError)
    assert await tunnel._problem() == 0
