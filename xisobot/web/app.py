"""Web App (Telegram Mini App): saved transactions, their original transcript, language setting."""

import math
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qsl

from aiogram.utils.web_app import safe_parse_webapp_init_data
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from ..db import Transaction
from ..extract import Category
from ..extract import Currency as CurrencyCode
from ..i18n import LANGUAGE_NAMES, catalog
from ..service import Service
from ..stats import Period, currencies, summary

STATIC = Path(__file__).parent / "static"
MAX_LOGIN_AGE = timedelta(hours=24)
PAGE = 30


class LanguageChoice(BaseModel):
    language: Literal["uz-latn", "uz-cyrl", "ru"]


class Change(BaseModel):
    category: Category


class FreshFiles(StaticFiles):
    """Have the browser check for a new version each time; Telegram's cache is otherwise hard to clear."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(service: Service, notify_paid: Callable[[int], Awaitable[None]] | None = None) -> FastAPI:
    app = FastAPI(title="Xisobot", docs_url=None, redoc_url=None, openapi_url=None)

    def current_user(authorization: Annotated[str, Header()] = "") -> int:
        """Telegram signs the user's identity with the bot token; accept nothing else."""
        scheme, _, init_data = authorization.partition(" ")
        try:
            if scheme != "tma":
                raise ValueError
            data = safe_parse_webapp_init_data(service.settings.bot_token, init_data)
        except ValueError:
            raise HTTPException(401) from None
        signed = data.auth_date if data.auth_date.tzinfo else data.auth_date.replace(tzinfo=UTC)
        if data.user is None or datetime.now(UTC) - signed > MAX_LOGIN_AGE:
            raise HTTPException(401)
        allowed = service.settings.allowed_user_ids
        if allowed and data.user.id not in allowed:
            raise HTTPException(403)
        return data.user.id

    UserId = Annotated[int, Depends(current_user)]

    async def subscriber(user_id: UserId) -> int:
        access, _ = await service.billing.access(user_id)
        if not access.allowed:
            raise HTTPException(402)
        return user_id

    Subscriber = Annotated[int, Depends(subscriber)]  # everything except the profile and the payment

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", FreshFiles(directory=STATIC))

    async def profile(user_id: int) -> dict:
        lang = await service.user_language(user_id)
        access, plan = await service.billing.access(user_id)
        left = access.until and max(0, math.ceil((access.until - datetime.now(UTC)) / timedelta(days=1)))
        subscription = {
            "state": access.state, "days_left": left, "price": float(plan.price), "period_days": plan.period_days,
            "can_pay": service.billing.click_ready and plan.price > 0,
            "demo": access.state == "free" and not service.billing.click_ready and plan.demo is not False,
        }  # fmt: skip
        return {"language": lang, "languages": LANGUAGE_NAMES, "strings": catalog(lang), "subscription": subscription}

    @app.get("/api/me")
    async def me(user_id: UserId) -> dict:
        return await profile(user_id)

    @app.put("/api/me/language")
    async def set_language(choice: LanguageChoice, user_id: UserId) -> dict:
        await service.set_language(user_id, choice.language)
        return await profile(user_id)

    @app.post("/api/payment")
    async def payment(user_id: UserId) -> dict:
        url = await service.billing.pay_url(user_id)
        if url is None:
            raise HTTPException(409)
        return {"url": url}

    @app.post("/click/{step}")
    async def click(step: Literal["prepare", "complete"], request: Request, tasks: BackgroundTasks) -> dict:
        form = dict(parse_qsl((await request.body())[:10_000].decode(errors="replace"), keep_blank_values=True))
        answer, paid_by = await service.billing.click(int(step == "complete"), form)
        if paid_by and notify_paid:
            tasks.add_task(notify_paid, paid_by)
        return answer

    def brief(x: Transaction) -> dict:
        return {
            "id": x.id, "type": x.type, "amount": float(x.amount), "currency": x.currency, "category": x.category,
            "description": x.description, "counterparty": x.counterparty, "date": x.occurred_on,
        }  # fmt: skip

    @app.get("/api/stats")
    async def stats(
        user_id: Subscriber,
        period: Period = "month",
        offset: Annotated[int, Query(ge=-20_000, le=0)] = 0,
        currency: CurrencyCode | None = None,
    ) -> dict:
        async with service.db.session() as s:
            used = await currencies(s, user_id)
            currency = currency or (used[0] if used else "UZS")
            try:
                result = await summary(s, user_id, currency, period, service.today(), offset)
            except (ValueError, OverflowError):  # before the year 1
                raise HTTPException(422) from None
        return result | {
            "currencies": used,
            "totals": {k: float(v) for k, v in result["totals"].items()},
            "previous": {k: float(v) for k, v in result["previous"].items()},
            "buckets": [b | {"expense": float(b["expense"]), "income": float(b["income"])} for b in result["buckets"]],
            "categories": {k: [c | {"total": float(c["total"])} for c in v] for k, v in result["categories"].items()},
        }

    @app.get("/api/transactions")
    async def transactions(
        user_id: Subscriber,
        skip: Annotated[int, Query(ge=0)] = 0,
        start: date | None = None,
        end: date | None = None,
        type: Literal["expense", "income"] | None = None,
        category: Category | None = None,
        currency: CurrencyCode | None = None,
    ) -> dict:
        query = select(Transaction).where(Transaction.user_id == user_id)
        if start:
            query = query.where(Transaction.occurred_on >= start)
        if end:
            query = query.where(Transaction.occurred_on <= end)
        for column, value in ((Transaction.type, type), (Transaction.category, category), (Transaction.currency, currency)):
            if value:
                query = query.where(column == value)
        query = query.order_by(Transaction.occurred_on.desc(), Transaction.id.desc()).offset(skip).limit(PAGE + 1)
        async with service.db.session() as s:
            rows = (await s.scalars(query)).all()
        return {"items": [brief(x) for x in rows[:PAGE]], "more": len(rows) > PAGE, "today": service.today()}

    @app.get("/api/transactions/{transaction_id}")
    async def transaction(transaction_id: int, user_id: Subscriber) -> dict:
        query = (
            select(Transaction)
            .where(Transaction.id == transaction_id, Transaction.user_id == user_id)
            .options(selectinload(Transaction.entry))
        )
        async with service.db.session() as s:
            x = await s.scalar(query)
        if x is None:
            raise HTTPException(404)
        return brief(x) | {"original": x.entry.original_text, "normalized": x.entry.normalized_text, "source": x.entry.source}

    @app.patch("/api/transactions/{transaction_id}")
    async def change(transaction_id: int, new: Change, user_id: Subscriber) -> dict:
        async with service.db.session() as s:
            x = await s.scalar(select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == user_id))
            if x is None:
                raise HTTPException(404)
            x.category = new.category
            return brief(x)

    @app.delete("/api/transactions/{transaction_id}", status_code=204)
    async def remove(transaction_id: int, user_id: Subscriber) -> None:
        async with service.db.session() as s:
            r = await s.execute(delete(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == user_id))
        if not r.rowcount:
            raise HTTPException(404)

    return app
