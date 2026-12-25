"""Speech to text on this machine with GigaAM Multilingual v2 (MIT licence). No key, no audio leaves the computer.

The model writes every phrase twice: once formatted ("50 000 so'm") and once word for word ("ellik ming so'm").
The formatted text is used, and an amount counts as clearly heard only when both versions agree on it.

This module needs PyTorch and about 1.6 GB of memory, so only the process in stt_worker.py imports it.
"""

import gc
import hashlib
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

import gigaam
import torch
from omegaconf import OmegaConf

from .amounts import find_amounts
from .stt import Word

log = logging.getLogger(__name__)

MODEL = "multilingual_v2_rnnt"
RATE = 16000
MAX_PART = 28.0
LANGUAGES = "uz-ru"  # both at once: the speaker may switch in mid-sentence


class Recognizer:
    def __init__(self) -> None:
        cache = os.environ.get("GIGAAM_CACHE") or os.path.expanduser("~/.cache/gigaam")
        self._model = load_compact(cache)
        self._vad = gigaam.load_model("vad", device="cpu", download_root=cache)

    def recognize(self, pcm: bytes) -> tuple[str, list[Word], list[tuple[int, int]]]:
        wave = torch.frombuffer(bytearray(pcm), dtype=torch.float32)
        with torch.inference_mode():
            speech = self._vad.speech_probs(wave)
            text, words, disputed = "", [], []
            for start, end in split(speech, self._vad.step_sec, len(wave) / RATE):
                piece = wave[round(start * RATE) : round(end * RATE)]
                encoded, lengths = self._model.forward(piece.unsqueeze(0), torch.tensor([len(piece)]), LANGUAGES)
                written, heard = self._read(encoded)
                spoken = self._model.decode(encoded, lengths)["raw"][0]
                if not written:
                    continue
                offset = len(text) + bool(text)
                text = f"{text} {written}" if text else written
                words += heard
                if amounts_differ(written, spoken):
                    log.info("the two transcripts disagree on an amount")
                    disputed.append((offset, offset + len(written)))
        return text, words, disputed

    def _read(self, encoded: torch.Tensor) -> tuple[str, list[Word]]:
        """Greedy decoding of the formatted text that also keeps the probability of each word."""
        head, decoding = self._model.heads["e2e"], self._model.decodings["e2e"]
        frames = encoded.transpose(1, 2).to(next(head.parameters()).dtype)
        tokens: list[int] = []
        scores: list[float] = []
        state, last = None, None
        prediction, next_state = head.decoder.predict(None, None, batch_size=1)
        for t in range(frames.shape[1]):
            for _ in range(decoding.max_symbols):
                logp = head.joint.joint(frames[:, t : t + 1], prediction)[0, 0, 0]
                score, token = logp.max(-1)
                if int(token) == decoding.blank_id:
                    break
                last, state = token.view(1, 1), next_state
                tokens.append(int(token))
                scores.append(float(score.exp()))
                prediction, next_state = head.decoder.predict(last, state, batch_size=1)

        words: list[Word] = []
        start = 0
        for i in range(1, len(tokens) + 1):
            if i == len(tokens) or decoding.tokenizer.id_to_str(tokens[i]).startswith("\u2581"):
                piece = decoding.tokenizer.decode(tokens[start:i]).strip()
                if piece:
                    # A word is only as certain as its least certain part: "15" and "50" differ in one.
                    words.append(Word(piece, min(scores[start:i])))
                start = i
        return decoding.tokenizer.decode(tokens).strip(), words


def load_compact(cache: str) -> torch.nn.Module:
    """The model with 8-bit weights: the same accuracy in our tests, with half the memory and time.

    The first start downloads 1.6 GB and writes a 0.9 GB compact copy; later starts read only that copy.
    """
    compact = os.path.join(cache, f"{MODEL}.int8-{torch.__version__.split('+')[0]}.pt")
    if not os.path.exists(compact):
        model = _convert(cache)
        torch.save(model, compact + ".part")
        os.replace(compact + ".part", compact)
        del model
        gc.collect()
    with _one_copy():
        return torch.load(compact, weights_only=False)  # our own file, written above


@contextmanager
def _one_copy() -> Iterator[None]:
    """Free every 8-bit weight right after its layer has packed it.

    torch.load keeps all of them until the end, so it needs 0.6 GB more. This leans on PyTorch's internals; the compact file
    belongs to one PyTorch version, and scripts/voice_eval.py shows whether the model still loads after an update.
    """
    rebuild, engine = torch._utils._rebuild_qtensor, torch.backends.quantized.engine
    nothing = torch._empty_affine_quantized([0], scale=1.0, zero_point=0, dtype=torch.qint8)
    used: list = []

    def free() -> None:
        while used:
            tensor, storage = used.pop()
            tensor.data = nothing
            storage._untyped_storage = torch.UntypedStorage(0)

    def rebuild_one(storage, *args):
        free()  # its layer is complete when the next weight begins
        tensor = rebuild(storage, *args)
        used.append((tensor, storage))
        return tensor

    torch._utils._rebuild_qtensor = rebuild_one
    torch.backends.quantized.engine = "fbgemm"  # it packs a copy; onednn would go on using the memory freed here
    try:
        yield
        free()
    finally:
        torch._utils._rebuild_qtensor = rebuild
        torch.backends.quantized.engine = engine


def _convert(cache: str) -> torch.nn.Module:
    """Build the 8-bit model layer by layer. gigaam.load_model would need 5 GB of memory at its peak."""
    log.info("preparing the speech model, this happens once")
    _, path = gigaam._download_model(MODEL, cache)
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "md5").hexdigest() != gigaam._MODEL_HASHES[MODEL]:
            raise RuntimeError(f"the model file is damaged, delete it and start again: {path}")
    checkpoint = torch.load(path, map_location="cpu", weights_only=False, mmap=True)
    cfg = OmegaConf.create(checkpoint["cfg"])
    gigaam._resolve_dual_tokenizers(MODEL, cfg, cache)

    original = torch.nn.Linear.__init__

    def without_memory(self, *args, **kwargs):
        original(self, *args, **kwargs | {"device": "meta"})

    torch.nn.Linear.__init__ = without_memory
    try:
        model = gigaam.GigaAMDualASR(cfg)
    finally:
        torch.nn.Linear.__init__ = original
    model.load_state_dict(checkpoint["state_dict"], assign=True)
    model.cfg.encoder_autocast_dtype = "float32"
    model.eval()
    for parent in list(model.modules()):
        for name, child in list(parent.named_children()):
            if type(child) is torch.nn.Linear:
                child.float().qconfig = torch.ao.quantization.default_dynamic_qconfig
                setattr(parent, name, torch.ao.nn.quantized.dynamic.Linear.from_float(child))
                child._parameters.clear()  # free the full-size weights now, not after the last layer
    return model.float()


def split(speech: torch.Tensor, step: float, duration: float) -> list[tuple[float, float]]:
    """Cut audio into parts the model can take (30 s), each at the quietest half second available.

    Shorter audio is never cut, so a pause inside "fifty ... thousand" doesn't break the amount.
    """
    if not len(speech) or float(speech.max()) < 0.5:
        return []
    width = max(1, round(0.5 / step))
    smooth = torch.nn.functional.avg_pool1d(speech.view(1, 1, -1), width, 1, width // 2, count_include_pad=False).view(-1)
    parts, start = [], 0.0
    while duration - start > MAX_PART:
        low, high = round((start + 10) / step), round((start + MAX_PART) / step)
        cut = (low + int(smooth[low:high].argmin())) * step
        parts.append((start, cut))
        start = cut
    return [*parts, (start, duration)]


def amounts_differ(written: str, spoken: str) -> bool:
    def clear(text: str) -> list:
        return [m.value for m in find_amounts(text) if m.strong and m.clear]

    return clear(written) != clear(spoken)
