"""The bot's side of the speech process, with a small stand-in for the model."""

import asyncio
import sys

import pytest

from xisobot import stt_process
from xisobot.stt import SttError
from xisobot.stt_process import LocalVoice

WORKER = """
import json, os, sys
from xisobot.stt_worker import read, write
out = sys.stdout.buffer
if {fail!r} == "memory":
    write(out, {{"error": "not enough memory"}}); sys.exit()
if {fail!r} == "start":
    sys.exit("no model here")
write(out, {{"ready": True}})
while (pcm := read(sys.stdin.buffer)) is not None:
    if pcm == b"crash":
        sys.stderr.write("out of memory\\n"); os._exit(9)
    write(out, {{"text": f"Taksiga {{len(pcm)}} ming so'm. {{os.getpid()}}", "words": [["Taksiga", 0.9]], "disputed": [[0, 3]]}})
"""


@pytest.fixture
async def voice(monkeypatch):
    async def same(audio):
        return audio

    monkeypatch.setattr(stt_process, "to_pcm", same)
    made = []

    def make(fail="", idle=60):
        made.append(LocalVoice(idle, (sys.executable, "-c", WORKER.format(fail=fail))))
        return made[-1]

    yield make
    for v in made:
        await v.close()


def pid(transcript):
    return transcript.text.split()[-1]


async def test_one_process_serves_all(voice):
    v = voice()
    a, b = await asyncio.gather(v.transcribe(b"x" * 50, "a.ogg"), v.transcribe(b"x" * 300_000, "b.ogg"))
    assert a.text.startswith("Taksiga 50 ming") and b.text.startswith("Taksiga 300000 ming") and pid(a) == pid(b)
    assert (a.language, a.words[0].confidence, a.disputed) == ("uz", 0.9, [(0, 3)])


async def test_memory_is_given_back_and_taken_again(voice):
    v = voice(idle=0.2)
    first = await v.transcribe(b"x", "a.ogg")
    process = v._process
    await asyncio.wait_for(process.wait(), 5)
    assert pid(await v.transcribe(b"x", "a.ogg")) != pid(first)


async def test_a_crash_is_only_an_error(voice):
    v = voice()
    await v.transcribe(b"x", "a.ogg")
    with pytest.raises(SttError, match="(?s)code 9.*out of memory"):
        await v.transcribe(b"crash", "a.ogg")
    assert (await v.transcribe(b"x", "a.ogg")).text


@pytest.mark.parametrize(("fail", "message"), [("memory", "not enough memory"), ("start", "no model here")])
async def test_no_model(voice, fail, message):
    for _ in range(2):
        with pytest.raises(SttError, match=message):
            await voice(fail).transcribe(b"x", "a.ogg")
