"""Logic around the local model. The model itself is measured with scripts/voice_eval.py."""

import pytest

pytest.importorskip("gigaam")
torch = pytest.importorskip("torch")

from xisobot.stt_local import MAX_PART, amounts_differ, split  # noqa: E402


@pytest.mark.parametrize(
    "written,spoken,differ",
    [
        ("Taksiga 50 000 so'm sarfladim.", "taksiga ellik ming so'm sarfladim", False),
        ("Taksiga 50 ming, ovqatga 30 ming.", "taksiga ellik ming ovqatga o'ttiz ming", False),
        ("Taksiga 15 000 so'm.", "taksiga ellik ming so'm", True),
        ("Потратил 1,5 миллиона.", "потратил полтора миллиона", False),
        ("Taksiga 50 ming.", "taksiga ellik ming ovqatga o'ttiz ming", True),
    ],
)
def test_two_transcripts_must_agree(written, spoken, differ):
    assert amounts_differ(written, spoken) is differ


def test_split():
    step = 0.04
    speech = torch.ones(round(70 / step))
    speech[round(20 / step) : round(21 / step)] = 0  # a pause at 20 s
    parts = split(speech, step, 70.0)
    assert 20 <= parts[0][1] <= 21
    assert parts[0][0] == 0 and parts[-1][1] == 70.0
    assert all(a[1] == b[0] for a, b in zip(parts, parts[1:], strict=False))
    assert all(e - s <= MAX_PART for s, e in parts)
    assert split(speech[:200], step, 8.0) == [(0.0, 8.0)]
    assert split(torch.zeros(100), step, 4.0) == []
