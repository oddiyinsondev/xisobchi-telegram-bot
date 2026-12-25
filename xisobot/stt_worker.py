"""The process that holds the local speech model. `LocalVoice` in stt_process.py starts it and talks to it over pipes.

Every message is a 4-byte length and that many bytes. In: samples as 32-bit floats. Out: JSON, first a "ready" line.
"""

import json
import logging
import os
import struct
import sys
from typing import BinaryIO

NEEDED = 2.3e9  # bytes: the model takes 1.8 GB at its peak, and the rest stays for other programs


def read(pipe: BinaryIO) -> bytes | None:
    head = pipe.read(4)
    return pipe.read(struct.unpack(">I", head)[0]) if len(head) == 4 else None


def write(pipe: BinaryIO, message: dict) -> None:
    body = json.dumps(message).encode()
    pipe.write(struct.pack(">I", len(body)) + body)
    pipe.flush()


def free_memory() -> int | None:
    """What Windows can still give to programs. When that runs out, other programs fail too, so we ask first."""
    if sys.platform != "win32":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong)
            for name in ("total", "available", "total_commit", "available_commit", "total_virtual", "available_virtual", "extended")
        ]

    status = Status(length=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.available_commit


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")  # to stderr, which the bot logs when something fails
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # whatever a library prints must not land between the answers
    free = free_memory()
    if free is not None and free < NEEDED:
        write(out, {"error": f"not enough memory: {free / 1e9:.1f} GB is free, {NEEDED / 1e9:.1f} GB is needed"})
        return
    from .stt_local import Recognizer

    recognizer = Recognizer()
    write(out, {"ready": True})
    while (pcm := read(sys.stdin.buffer)) is not None:
        text, words, disputed = recognizer.recognize(pcm)
        write(out, {"text": text, "words": [[w.text, w.confidence] for w in words], "disputed": disputed})


if __name__ == "__main__":
    main()
