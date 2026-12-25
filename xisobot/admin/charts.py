"""Numbers prepared for the bar charts and rings in the templates."""

from datetime import date, timedelta

from django.utils import timezone


def round_up(n: float) -> int:
    """The top of a chart: 2, 4, 10, 20, 40, 100, ..."""
    step = 1
    while True:
        for k in (2, 4, 10):
            if n <= k * step:
                return k * step
        step *= 10


def daily(values: dict[date, float], length: int) -> dict:
    today = timezone.localdate()
    days = [{"date": d, "n": values.get(d, 0)} for d in (today - timedelta(days=i) for i in range(length - 1, -1, -1))]
    top = round_up(max(d["n"] for d in days))
    for d in days:
        d["height"] = round(float(d["n"]) / top * 100, 1)
    for d in days[:: {7: 1, 30: 7, 90: 21}[length]]:
        d["label"] = True
    return {"days": days, "top": top, "middle": top // 2, "length": length}


def ring(parts: list[dict]) -> list[dict]:
    """Add to each part its share of the whole and its place on the ring, in percent."""
    total, done = sum(x["n"] for x in parts), 0.0
    for x in parts:
        x["part"], x["start"] = (x["n"] / total * 100 if total else 0), -done
        x["share"] = round(x["part"])
        done += x["part"]
    return parts
