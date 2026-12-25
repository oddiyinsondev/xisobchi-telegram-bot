"""The paid subscription: free trial, access, and payments through Click (SHOP API, https://docs.click.uz).

Click calls /click/prepare before it takes the money and /click/complete after it. Access is extended only by a signed
`complete`, never by the user coming back from the payment page.
"""

import hashlib
import hmac
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urlencode

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings
from .db import Database, Payment, Plan, User, get_user

log = logging.getLogger(__name__)
PAY_URL = "https://my.click.uz/services/pay"

# Answers that Click defines
SUCCESS = (0, "Success")
BAD_SIGNATURE = (-1, "SIGN CHECK FAILED!")
BAD_AMOUNT = (-2, "Incorrect parameter amount")
BAD_ACTION = (-3, "Action not found")
ALREADY_PAID = (-4, "Already paid")
NO_ORDER = (-5, "User does not exist")
NO_TRANSACTION = (-6, "Transaction does not exist")
BAD_REQUEST = (-8, "Error in request from click")
CANCELLED = (-9, "Transaction cancelled")


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)  # SQLite returns times without a zone


@dataclass(frozen=True)
class Access:
    state: Literal["free", "trial", "paid", "expired"]  # free: the owner has not switched payments on
    until: datetime | None = None

    @property
    def allowed(self) -> bool:
        return self.state != "expired"


async def get_plan(s: AsyncSession) -> Plan:
    plan = await s.get(Plan, 1)
    if plan is None:
        plan = Plan(id=1)
        s.add(plan)
        await s.flush()
    return plan


def trial_end(user: User, plan: Plan) -> datetime:
    """People who joined before payments were switched on get their free days from that moment."""
    start = max(_utc(user.created_at), _utc(plan.enabled_at)) if plan.enabled_at else _utc(user.created_at)
    return start + timedelta(days=plan.trial_days)


def access(user: User, plan: Plan, now: datetime | None = None) -> Access:
    now = now or datetime.now(UTC)
    if not plan.paid_mode:
        return Access("free")
    if user.paid_until and _utc(user.paid_until) > now:
        return Access("paid", _utc(user.paid_until))
    end = trial_end(user, plan)
    return Access("trial" if end > now else "expired", end)


class Billing:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings
        self.return_url = ""  # the bot's address, known after it connects

    @property
    def click_ready(self) -> bool:
        x = self.settings
        return bool(x.click_service_id and x.click_merchant_id and x.click_secret_key)

    async def access(self, user_id: int) -> tuple[Access, Plan]:
        async with self.db.session() as s:
            plan = await get_plan(s)
            return access(await get_user(s, user_id), plan), plan

    async def pay_url(self, user_id: int) -> str | None:
        """Create an order at the present price and return the address of its payment page."""
        if not self.click_ready:
            return None
        async with self.db.session() as s:
            plan = await get_plan(s)
            if not plan.paid_mode or plan.price <= 0:
                return None
            await get_user(s, user_id)
            unused = select(Payment).where(
                Payment.user_id == user_id, Payment.status == "created", Payment.method == "click",
                Payment.amount == plan.price, Payment.days == plan.period_days,
            )  # fmt: skip
            order = (await s.scalars(unused.limit(1))).first()
            if order is None:
                order = Payment(user_id=user_id, amount=plan.price, days=plan.period_days, method="click", status="created")
                s.add(order)
                await s.flush()
            query = {
                "service_id": self.settings.click_service_id, "merchant_id": self.settings.click_merchant_id,
                "amount": f"{order.amount:.2f}", "transaction_param": order.id,
            }  # fmt: skip
        if self.return_url:
            query["return_url"] = self.return_url
        return f"{PAY_URL}?{urlencode(query)}"

    async def click(self, action: Literal[0, 1], form: dict[str, str]) -> tuple[dict, int | None]:
        """Answer Click. The second value is the user whose subscription was just extended."""
        (code, note), order_id, user_id = await self._click(action, form)
        if code:
            log.warning("click: action %s for order %s refused: %s", action, form.get("merchant_trans_id", "")[:20], note)
        answer = {
            "click_trans_id": form.get("click_trans_id"), "merchant_trans_id": form.get("merchant_trans_id"),
            "merchant_confirm_id" if action else "merchant_prepare_id": order_id, "error": code, "error_note": note,
        }  # fmt: skip
        return answer, user_id

    def _signed(self, action: int, form: dict[str, str]) -> bool:
        prepared = form["merchant_prepare_id"] if action else ""
        text = "".join(
            [form["click_trans_id"], form["service_id"], self.settings.click_secret_key, form["merchant_trans_id"], prepared,
             form["amount"], form["action"], form["sign_time"]]
        )  # fmt: skip
        return hmac.compare_digest(hashlib.md5(text.encode()).hexdigest().encode(), form["sign_string"].lower().encode())

    async def _click(self, action: int, form: dict[str, str]) -> tuple[tuple[int, str], int | None, int | None]:
        if not self.click_ready:
            return BAD_REQUEST, None, None
        try:
            if not self._signed(action, form):
                return BAD_SIGNATURE, None, None
            amount, error, trans = Decimal(form["amount"]), int(form.get("error") or 0), int(form["click_trans_id"])
        except (KeyError, ValueError, InvalidOperation):
            return BAD_REQUEST, None, None
        if form["service_id"] != self.settings.click_service_id:
            return BAD_REQUEST, None, None
        if form["action"] != str(action):
            return BAD_ACTION, None, None
        order_id = int(form["merchant_trans_id"]) if form["merchant_trans_id"].isdecimal() and len(form["merchant_trans_id"]) < 18 else 0

        async with self.db.session() as s:
            order = await s.get(Payment, order_id)
            if order is None or order.method != "click":
                return NO_ORDER, None, None
            if action and form["merchant_prepare_id"] != str(order.id):
                return NO_TRANSACTION, None, None
            if order.status == "paid":
                return ALREADY_PAID, order.id, None
            if order.status == "cancelled":
                return CANCELLED, order.id, None
            if amount != order.amount:
                return BAD_AMOUNT, order.id, None
            if not action:
                if error < 0:
                    return CANCELLED, order.id, None
                order.status, order.click_trans_id = "prepared", trans
                return SUCCESS, order.id, None
            if order.status != "prepared":
                return NO_TRANSACTION, order.id, None
            result = "cancelled" if error < 0 else "paid"
            now = datetime.now(UTC)
            changed = await s.execute(
                update(Payment)
                .where(Payment.id == order.id, Payment.status == "prepared")
                .values(status=result, click_trans_id=trans, paid_at=now if result == "paid" else None)
                .execution_options(synchronize_session=False)
            )
            if not changed.rowcount:  # the same request arrived twice at once
                return ALREADY_PAID, order.id, None
            if result == "cancelled":
                return CANCELLED, order.id, None
            user, plan = await get_user(s, order.user_id), await get_plan(s)
            # Whatever is left of the trial or of the paid time is kept.
            start = max(now, trial_end(user, plan), _utc(user.paid_until) if user.paid_until else now)
            user.paid_until = start + timedelta(days=order.days)
            log.info("click: order %s paid", order.id)
            return SUCCESS, order.id, user.id
