"""Totals for a day, week, month or year. One currency at a time: sums of different currencies mean nothing."""

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import Transaction as T

Period = Literal["day", "week", "month", "year"]
KINDS = ("expense", "income")


@dataclass(frozen=True)
class Range:
    start: date
    end: date  # inclusive


def _add_months(first: date, months: int) -> date:
    n = first.year * 12 + first.month - 1 + months
    return date(n // 12, n % 12 + 1, 1)


def period_range(period: Period, today: date, offset: int = 0) -> Range:
    """The calendar period that contains today, or an earlier one for a negative offset."""
    if period == "day":
        day = today + timedelta(days=offset)
        return Range(day, day)
    if period == "week":
        start = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
        return Range(start, start + timedelta(days=6))
    step = 1 if period == "month" else 12
    first = today.replace(day=1) if period == "month" else date(today.year, 1, 1)
    start = _add_months(first, offset * step)
    return Range(start, _add_months(start, step) - timedelta(days=1))


def previous_range(period: Period, today: date, offset: int) -> Range:
    """What to compare with: the previous period, cut at today's position when this one isn't over."""
    before = period_range(period, today, offset - 1)
    if offset < 0 or period == "day":
        return before
    if period == "week":
        end = today - timedelta(weeks=1)
    else:
        month = _add_months(today.replace(day=1), -1 if period == "month" else -12)
        end = month.replace(day=min(today.day, calendar.monthrange(month.year, month.month)[1]))
    return Range(before.start, end)


async def currencies(s: AsyncSession, user_id: int) -> list[str]:
    """Currencies this user has records in, the most used first."""
    rows = await s.execute(select(T.currency).where(T.user_id == user_id).group_by(T.currency).order_by(func.count().desc(), T.currency))
    return list(rows.scalars())


async def _daily(s: AsyncSession, user_id: int, currency: str, r: Range):
    return await s.execute(
        select(T.occurred_on, T.type, T.category, func.sum(T.amount), func.count())
        .where(T.user_id == user_id, T.currency == currency, T.occurred_on.between(r.start, r.end))
        .group_by(T.occurred_on, T.type, T.category)
    )


async def summary(s: AsyncSession, user_id: int, currency: str, period: Period, today: date, offset: int = 0) -> dict:
    r = period_range(period, today, offset)
    totals = dict.fromkeys(KINDS, Decimal(0))
    buckets: dict[date, dict[str, Decimal]] = {}
    day = r.start
    while day <= r.end:
        buckets[day] = dict.fromkeys(KINDS, Decimal(0))
        day = _add_months(day, 1) if period == "year" else day + timedelta(days=1)
    categories: dict[str, dict[str, list]] = {k: defaultdict(lambda: [Decimal(0), 0]) for k in KINDS}
    for occurred, kind, category, amount, count in await _daily(s, user_id, currency, r):
        amount = Decimal(amount)
        totals[kind] += amount
        buckets[occurred.replace(day=1) if period == "year" else occurred][kind] += amount
        categories[kind][category][0] += amount
        categories[kind][category][1] += count

    before = dict.fromkeys(KINDS, Decimal(0))
    for _, kind, _, amount, _ in await _daily(s, user_id, currency, previous_range(period, today, offset)):
        before[kind] += Decimal(amount)

    elapsed = (min(r.end, max(today, r.start)) - r.start).days + 1
    return {
        "start": r.start,
        "end": r.end,
        "today": today,
        "currency": currency,
        "days": elapsed,
        "totals": totals,
        "previous": before,
        "buckets": [{"date": d, **v} for d, v in buckets.items()],
        "categories": {
            k: [
                {"category": c, "total": total, "count": count}
                for c, (total, count) in sorted(categories[k].items(), key=lambda x: (-x[1][0], x[0]))
            ]
            for k in KINDS
        },
    }
