from datetime import date as d

import pytest

from xisobot.stats import Range, period_range, previous_range


@pytest.mark.parametrize(
    "period,offset,start,end",
    [
        ("week", 0, d(2026, 12, 21), d(2026, 12, 27)),
        ("week", -1, d(2026, 12, 14), d(2026, 12, 20)),
        ("month", 0, d(2026, 12, 1), d(2026, 12, 31)),
        ("month", -10, d(2026, 2, 1), d(2026, 2, 28)),
        ("month", -12, d(2025, 12, 1), d(2025, 12, 31)),
        ("year", -1, d(2025, 1, 1), d(2025, 12, 31)),
    ],
)
def test_periods(period, offset, start, end):
    assert period_range(period, d(2026, 12, 23), offset) == Range(start, end)


@pytest.mark.parametrize(
    "period,today,offset,start,end",
    [
        ("month", d(2026, 12, 23), 0, d(2026, 11, 1), d(2026, 11, 23)),  # the same part of last month
        ("month", d(2026, 3, 31), 0, d(2026, 2, 1), d(2026, 2, 28)),
        ("month", d(2026, 1, 5), 0, d(2025, 12, 1), d(2025, 12, 5)),
        ("month", d(2026, 12, 23), -1, d(2026, 10, 1), d(2026, 10, 31)),  # a finished month: all of the one before
        ("week", d(2026, 12, 23), 0, d(2026, 12, 14), d(2026, 12, 16)),
        ("year", d(2028, 2, 29), 0, d(2027, 1, 1), d(2027, 2, 28)),
    ],
)
def test_comparison(period, today, offset, start, end):
    assert previous_range(period, today, offset) == Range(start, end)


def test_one_day():
    today = d(2026, 12, 23)
    assert period_range("day", today) == period_range("day", today, 0)
    r = period_range("day", today, -23)
    assert (r.start, r.end) == (d(2026, 11, 30), d(2026, 11, 30))
    assert previous_range("day", today, 0).start == d(2026, 12, 22)
