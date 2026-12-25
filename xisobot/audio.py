"""Audio decoding with ffmpeg."""

import asyncio
import shutil


class AudioError(Exception):
    pass


def ffmpeg_path() -> str:
    """ffmpeg from PATH, or the copy that the imageio-ffmpeg package brings (handy on Windows)."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
    except ImportError:
        raise AudioError("ffmpeg is not installed") from None
    return imageio_ffmpeg.get_ffmpeg_exe()


async def _convert(audio: bytes, *output: str) -> bytes:
    proc = await asyncio.create_subprocess_exec(
        ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-vn", "-ac", "1", "-ar", "16000", *output, "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    try:
        out, err = await asyncio.wait_for(proc.communicate(audio), 120)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise AudioError("conversion timed out") from None
    if proc.returncode or not out:
        raise AudioError(err.decode(errors="replace")[:300])
    return out


async def to_ogg(audio: bytes) -> bytes:
    """Convert any audio to 16 kHz mono Opus, for providers that can't read the original."""
    return await _convert(audio, "-c:a", "libopus", "-b:a", "32k", "-f", "ogg")


async def to_pcm(audio: bytes) -> bytes:
    """Decode any audio to raw 16 kHz mono 32-bit float samples."""
    return await _convert(audio, "-c:a", "pcm_f32le", "-f", "f32le")
