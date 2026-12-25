import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import ASGITransport, AsyncClient
from test_web import login

from xisobot.billing import access, get_plan, trial_end
from xisobot.db import Plan, User
from xisobot.web.app import create_app

NOW = datetime.now(UTC)
DAY = timedelta(days=1)


def plan(**kw):
    return Plan(**{"paid_mode": True, "price": Decimal(30000), "period_days": 30, "trial_days": 3, "enabled_at": NOW - 100 * DAY} | kw)


@pytest.mark.parametrize(
    ("terms", "joined", "paid_until", "state"),
    [
        ({"paid_mode": False}, NOW - 50 * DAY, None, "free"),
        ({}, NOW - 2 * DAY, None, "trial"),
        ({}, NOW - 3 * DAY, None, "expired"),
        ({"enabled_at": NOW - DAY}, NOW - 50 * DAY, None, "trial"),  # joined long before payments began
        ({}, NOW - 50 * DAY, NOW + DAY, "paid"),
        ({}, NOW - 50 * DAY, NOW - DAY, "expired"),
        ({"trial_days": 0}, NOW - timedelta(minutes=1), None, "expired"),
    ],
)
def test_access(terms, joined, paid_until, state):
    assert access(User(created_at=joined, paid_until=paid_until), plan(**terms), NOW).state == state


@pytest.fixture
def paid(service):
    x = service.settings
    x.click_service_id, x.click_merchant_id, x.click_secret_key = "11", "22", "secret"

    async def set_up(joined=NOW - 10 * DAY, **terms):
        async with service.db.session() as s:
            s.add(User(id=777, created_at=joined))
            p = await get_plan(s)
            for k, v in ({"paid_mode": True, "price": Decimal(30000), "enabled_at": NOW - 100 * DAY} | terms).items():
                setattr(p, k, v)

    return set_up


@pytest.fixture
async def thanked():
    return []


@pytest.fixture
async def client(service, thanked):
    async def notify(user_id):
        thanked.append(user_id)

    async with AsyncClient(transport=ASGITransport(create_app(service, notify)), base_url="http://x") as c:
        yield c


async def order(client):
    url = (await client.post("/api/payment", headers=login())).json()["url"]
    query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    assert url.startswith("https://my.click.uz/services/pay?") and (query["service_id"], query["merchant_id"]) == ("11", "22")
    return query


async def click(client, step, order_id, amount="30000", secret="secret", **kw):
    action = "1" if step == "complete" else "0"
    f = {
        "click_trans_id": "900", "service_id": "11", "click_paydoc_id": "5", "merchant_trans_id": str(order_id), "amount": amount,
        "action": action, "error": "0", "error_note": "", "sign_time": "2026-12-23 10:00:00",
    } | ({"merchant_prepare_id": str(order_id)} if step == "complete" else {}) | kw  # fmt: skip
    text = f["click_trans_id"] + f["service_id"] + secret + f["merchant_trans_id"] + f.get("merchant_prepare_id", "")
    f["sign_string"] = hashlib.md5((text + f["amount"] + f["action"] + f["sign_time"]).encode()).hexdigest()
    r = await client.post(f"/click/{step}", data=f)
    assert r.status_code == 200
    return r.json()


async def state(client):
    return (await client.get("/api/me", headers=login())).json()["subscription"]


async def test_payment_opens_the_app(client, paid, thanked):
    await paid()
    assert (await state(client))["state"] == "expired"
    for path in ("/api/stats", "/api/transactions", "/api/transactions/1"):
        assert (await client.get(path, headers=login())).status_code == 402
    q = await order(client)
    assert q["amount"] == "30000.00" and await order(client) == q  # opening the page again reuses the order
    n = q["transaction_param"]
    r = await click(client, "prepare", n)
    assert (r["error"], r["merchant_prepare_id"], r["click_trans_id"]) == (0, int(n), "900")
    assert (await state(client))["state"] == "expired" and thanked == []
    r = await click(client, "complete", n)
    assert (r["error"], r["merchant_confirm_id"]) == (0, int(n))
    x = await state(client)
    assert (x["state"], x["days_left"]) == ("paid", 30) and thanked == [777]
    assert (await client.get("/api/stats", headers=login())).status_code == 200

    # Click repeats a request when it got no answer
    assert (await click(client, "complete", n))["error"] == -4
    assert (await click(client, "prepare", n))["error"] == -4
    assert (await state(client))["days_left"] == 30 and thanked == [777]


async def test_paying_early_keeps_the_rest_of_the_trial(client, paid):
    await paid(joined=NOW - DAY)
    assert (await state(client))["days_left"] == 2
    n = (await order(client))["transaction_param"]
    await click(client, "prepare", n)
    await click(client, "complete", n)
    assert (await state(client))["days_left"] == 32


async def test_wrong_requests_change_nothing(client, paid, service, thanked):
    await paid()
    n = (await order(client))["transaction_param"]
    assert (await click(client, "prepare", n, secret="guess"))["error"] == -1
    assert (await click(client, "prepare", n, amount="1000"))["error"] == -2
    assert (await click(client, "prepare", n, action="1"))["error"] == -3
    assert (await click(client, "prepare", 999))["error"] == -5
    assert (await click(client, "prepare", "abc"))["error"] == -5
    assert (await click(client, "prepare", n, service_id="12"))["error"] == -8
    assert (await click(client, "complete", n))["error"] == -6  # never prepared
    assert (await client.post("/click/prepare", data={"a": "b"})).json()["error"] == -8
    await click(client, "prepare", n)
    assert (await click(client, "complete", n, secret="guess"))["error"] == -1
    assert (await click(client, "complete", n, amount="1"))["error"] == -2
    assert (await click(client, "complete", n, merchant_prepare_id="77"))["error"] == -6
    assert (await click(client, "complete", n, error="-5017"))["error"] == -9  # the bank refused
    assert (await click(client, "complete", n))["error"] == -9
    assert (await state(client))["state"] == "expired" and thanked == []
    assert (await order(client))["transaction_param"] != n  # another try gets a new order
    assert (await client.post("/click/other")).status_code == 422


async def test_without_the_secret_nothing_is_accepted(client, paid, service):
    await paid()
    n = (await order(client))["transaction_param"]
    service.settings.click_secret_key = ""
    assert (await click(client, "prepare", n, secret=""))["error"] == -8
    assert (await client.post("/api/payment", headers=login())).status_code == 409


async def test_price_of_an_order_does_not_change(client, paid, service):
    await paid()
    old = await order(client)
    async with service.db.session() as s:
        (await get_plan(s)).price = Decimal(50000)
    assert (await order(client))["amount"] == "50000.00"
    assert (await click(client, "prepare", old["transaction_param"]))["error"] == 0


async def test_free_until_switched_on(client, service):
    x = await state(client)
    assert x["state"] == "free" and (await client.get("/api/stats", headers=login())).status_code == 200
    assert (await client.post("/api/payment", headers=login())).status_code == 409


async def test_trial_end_is_the_later_start():
    p = plan(enabled_at=NOW)
    assert trial_end(User(created_at=NOW - 9 * DAY), p) == NOW + 3 * DAY
    assert trial_end(User(created_at=NOW + DAY), p) == NOW + 4 * DAY


async def test_demo_until_click_is_connected(client, service):
    x = await state(client)
    assert x["demo"] is True and not x["can_pay"] and x["state"] == "free"
    async with service.db.session() as s:
        (await get_plan(s)).demo = False
    assert (await state(client))["demo"] is False
    async with service.db.session() as s:
        (await get_plan(s)).demo = True
    x = service.settings
    x.click_service_id, x.click_merchant_id, x.click_secret_key = "11", "22", "secret"
    assert (await state(client))["demo"] is False


async def test_statistics_before_the_first_year(client):
    assert (await client.get("/api/stats?period=year&offset=-20000", headers=login())).status_code == 422
