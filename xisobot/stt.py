"""Speech to text. Swap the provider by implementing SpeechToText."""

import asyncio
import math
from dataclasses import dataclass, field
from typing import Protocol

import httpx


class SttError(Exception):
    """The provider could not be reached or refused the file."""


@dataclass(frozen=True)
class Word:
    text: str
    confidence: float | None = None


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str  # "uz", "ru", or whatever else the provider reported
    words: list[Word] = field(default_factory=list)
    disputed: list[tuple[int, int]] = field(default_factory=list)  # ranges the provider itself isn't sure of

    @property
    def confidence(self) -> float | None:
        known = [w.confidence for w in self.words if w.confidence is not None]
        return sum(known) / len(known) if known else None

    def low_confidence_spans(self, threshold: float) -> list[tuple[int, int]]:
        """Character ranges of `text` whose words were heard poorly."""
        spans, pos = list(self.disputed), 0
        for w in self.words:
            at = self.text.find(w.text, pos)
            if at < 0:
                continue
            pos = at + len(w.text)
            if w.confidence is not None and w.confidence < threshold:
                spans.append((at, pos))
        return spans


class SpeechToText(Protocol):
    name: str
    formats: frozenset[str]  # ffprobe-style format names accepted without conversion

    async def transcribe(self, audio: bytes, filename: str, force_uzbek: bool = False) -> Transcript: ...

    async def close(self) -> None: ...


_LANGUAGE = {"uzb": "uz", "uz": "uz", "rus": "ru", "ru": "ru"}


class ElevenLabs:
    """ElevenLabs Scribe. Without language_code it detects the language by itself."""

    name = "elevenlabs"
    formats = frozenset({"ogg", "opus", "oga", "mp3", "m4a", "wav", "flac", "aac", "webm", "aiff"})

    def __init__(self, api_key: str, model: str, base_url: str, client: httpx.AsyncClient | None = None):
        self.name = f"elevenlabs/{model}"
        self._model = model
        self._url = f"{base_url}/v1/speech-to-text"
        self._headers = {"xi-api-key": api_key}
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(180, connect=10))

    async def transcribe(self, audio: bytes, filename: str, force_uzbek: bool = False) -> Transcript:
        data: dict[str, object] = {
            "model_id": self._model,
            "tag_audio_events": "false",
            "timestamps_granularity": "word",
        }
        if force_uzbek:
            data |= {"language_code": "uzb", "secondary_language_codes": ["rus"]}
        for attempt in range(3):
            try:
                r = await self._client.post(self._url, headers=self._headers, data=data, files={"file": (filename, audio)})
            except httpx.TransportError as e:
                error = SttError(f"connection failed: {type(e).__name__}")
            else:
                if r.status_code == 200:
                    return self._read(r.json())
                error = SttError(f"HTTP {r.status_code}: {r.text[:300]}")
                if r.status_code != 429 and r.status_code < 500:
                    raise error
            if attempt < 2:
                await asyncio.sleep(1.5 * (attempt + 1))
        raise error

    async def close(self) -> None:
        await self._client.aclose()

    @staticmethod
    def _read(body: dict) -> Transcript:
        words = [
            Word(w["text"], math.exp(w["logprob"]) if w.get("logprob") is not None else None)
            for w in body.get("words") or []
            if w.get("type", "word") == "word"
        ]
        code = (body.get("language_code") or "").lower()
        return Transcript((body.get("text") or "").strip(), _LANGUAGE.get(code, code or "unknown"), words)
