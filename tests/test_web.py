import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import httpx
import pytest
from conftest import TOKEN

from xisobot.i18n import _S
from xisobot.web.app import create_app


def login(user_id=777, age=0, token=TOKEN):
    data = {"auth_date": str(int(time.time()) - age), "user": json.dumps({"id": user_id, "first_name": "T"})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return {"Authorization": "tma " + urlencode(data)}


@pytest.fixture
async def client(service):
    transport = httpx.ASGITransport(create_app(service))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def add(service, text, user=777):
    card = await service.handle_text(user, text)
    await service.handle_button(user, card.buttons[0][0][1])


async def test_original_text_is_in_the_details(client, service):
    await add(service, "Бугун овқатга 60 минг сўм кетди.")
    (row,) = (await client.get("/api/transactions", headers=login())).json()["items"]
    assert (row["amount"], row["currency"], row["type"]) == (60_000, "UZS", "expense")
    x = (await client.get(f"/api/transactions/{row['id']}", headers=login())).json()
    assert x["original"] == "Бугун овқатга 60 минг сўм кетди."
    assert x["normalized"] == "Bugun ovqatga 60 000 so'm ketdi."
    assert (await client.get(f"/api/transactions/{row['id']}", headers=login(999))).status_code == 404
    assert (await client.get("/api/transactions", headers=login(999))).json()["items"] == []


async def test_language_setting_is_shared_with_the_bot(client, service):
    r = await client.put("/api/me/language", headers=login(), json={"language": "ru"})
    assert r.json()["strings"]["settings"] == "Настройки"
    assert "Проверьте" in (await service.handle_text(777, "Taksiga 50 ming sarfladim")).text
    assert (await client.put("/api/me/language", headers=login(), json={"language": "en"})).status_code == 422


@pytest.mark.parametrize("headers", [{}, {"Authorization": "tma x=1"}, login(token="1:FAKE"), login(age=90_000)])
async def test_login_is_required(client, headers):
    assert (await client.get("/api/me", headers=headers)).status_code == 401


async def test_paging(client, service):
    for n in range(1, 33):
        await add(service, f"Taksiga {n} ming so'm sarfladim")
    first = (await client.get("/api/transactions", headers=login())).json()
    assert len(first["items"]) == 30 and first["more"]
    rest = (await client.get(f"/api/transactions?skip=30", headers=login())).json()
    assert [x["amount"] for x in rest["items"]] == [2_000, 1_000] and not rest["more"]


async def test_statistics(client, service):
    for text in ("Taksiga 50 ming sarfladim", "Ovqatga 150 ming sarfladim", "Taksiga 100 ming sarfladim", "Mijozdan 3 million oldim", "Kitobga 20 dollar sarfladim"):
        await add(service, text)
    await add(service, "Taksiga 999 ming sarfladim", user=5)  # someone else's
    x = (await client.get("/api/stats", headers=login())).json()
    assert x["currencies"] == ["UZS", "USD"] and x["currency"] == "UZS"
    assert x["totals"] == {"expense": 300_000, "income": 3_000_000}
    assert [(c["category"], c["total"], c["count"]) for c in x["categories"]["expense"]] == [("food", 150_000, 1), ("transport", 150_000, 2)]
    assert sum(b["expense"] for b in x["buckets"]) == 300_000
    assert (await client.get("/api/stats?currency=USD&period=year", headers=login())).json()["totals"]["expense"] == 20
    assert (await client.get("/api/stats?offset=-1", headers=login())).json()["totals"]["expense"] == 0
    assert (await client.get("/api/stats")).status_code == 401
    assert (await client.get("/api/stats?currency=XXX", headers=login())).status_code == 422
    found = (await client.get("/api/transactions?category=transport&type=expense", headers=login())).json()["items"]
    assert [i["amount"] for i in found] == [100_000, 50_000]
    text = (await service.stats(777)).text
    assert "300 000 so‘m" in text and "(50%)" in text and "20 dollar" in text


async def test_change_and_delete(client, service):
    await add(service, "Taksiga 50 ming sarfladim")
    (row,) = (await client.get("/api/transactions", headers=login())).json()["items"]
    path = f"/api/transactions/{row['id']}"
    assert (await client.patch(path, headers=login(999), json={"category": "food"})).status_code == 404
    assert (await client.patch(path, headers=login(), json={"category": "nonsense"})).status_code == 422
    assert (await client.patch(path, headers=login(), json={"category": "food"})).json()["category"] == "food"
    assert (await client.delete(path, headers=login(999))).status_code == 404
    assert (await client.delete(path, headers=login())).status_code == 204
    assert (await client.get("/api/transactions", headers=login())).json()["items"] == []


async def test_page_files_are_served(client):
    for path in ("/", "/static/app.js", "/static/app.css"):
        r = await client.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"


def test_every_string_has_three_languages():
    for key, versions in _S.items():
        assert len(versions) == 3 and all(versions), key
        fields = [sorted(p for p in ("{n}", "{x}") if p in v) for v in versions]
        assert fields[0] == fields[1] == fields[2], key
        assert not any("а" <= c <= "я" for c in versions[0].lower()), key
