import asyncio
import math
import shutil

import httpx
import pytest
import respx

from xisobot.audio import AudioError, to_ogg
from xisobot.stt import ElevenLabs, SttError, Transcript, Word

URL = "https://stt.test/v1/speech-to-text"


@pytest.fixture
def client(monkeypatch):
    async def no_wait(_):
        pass

    monkeypatch.setattr("xisobot.stt.asyncio.sleep", no_wait)
    return ElevenLabs("key", "scribe_v3", "https://stt.test")


@respx.mock
async def test_language_is_detected_by_the_provider(client):
    route = respx.post(URL).respond(json={
        "language_code": "uzb", "language_probability": 0.98, "text": "Taksiga 50 ming.",
        "words": [
            {"text": "Taksiga", "type": "word", "logprob": math.log(0.9)}, {"text": " ", "type": "spacing", "logprob": 0},
            {"text": "50", "type": "word", "logprob": math.log(0.3)}, {"text": " ", "type": "spacing", "logprob": 0},
            {"text": "ming.", "type": "word", "logprob": math.log(0.9)},
        ],
    })  # fmt: skip
    heard = await client.transcribe(b"OggS", "voice.ogg")
    assert (heard.text, heard.language) == ("Taksiga 50 ming.", "uz")
    assert heard.confidence == pytest.approx(0.7)
    assert heard.low_confidence_spans(0.5) == [(8, 10)]
    request = route.calls[0].request
    assert request.headers["xi-api-key"] == "key"
    assert b"scribe_v3" in request.content and b"language_code" not in request.content


@respx.mock
async def test_temporary_errors_are_retried(client):
    route = respx.post(URL).mock(side_effect=[
        httpx.Response(429), httpx.ConnectError("x"), httpx.Response(200, json={"text": "Привет", "language_code": "rus", "words": []}),
    ])  # fmt: skip
    assert (await client.transcribe(b"x", "voice.ogg")).language == "ru"
    assert route.call_count == 3


@respx.mock
async def test_permanent_error_is_not_retried(client):
    route = respx.post(URL).respond(401, text="bad key")
    with pytest.raises(SttError, match="401"):
        await client.transcribe(b"x", "voice.ogg")
    assert route.call_count == 1


def test_unknown_confidence():
    assert Transcript("a", "uz", [Word("a")]).confidence is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
async def test_conversion():
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=1", "-f", "ac3", "pipe:1",
        stdout=asyncio.subprocess.PIPE,
    )  # fmt: skip
    ac3, _ = await proc.communicate()
    assert (await to_ogg(ac3)).startswith(b"OggS")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
async def test_conversion_of_garbage():
    with pytest.raises(AudioError):
        await to_ogg(b"this is not audio")
