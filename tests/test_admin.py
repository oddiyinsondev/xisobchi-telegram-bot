"""The admin site on a database that the bot created. Django can be set up only once per process, hence one database."""

import asyncio
import sqlite3
from datetime import timedelta

import pytest

from xisobot.admin import create_admin
from xisobot.config import Settings
from xisobot.db import Database

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    folder = tmp_path_factory.mktemp("admin")
    settings = Settings(_env_file=None, bot_token="1:a", database_url=f"sqlite+aiosqlite:///{folder}/x.db", media_dir=str(folder / "media"))

    async def create():
        db = Database(settings.database_url)
        await db.create_tables()
        await db.close()

    asyncio.run(create())
    create_admin(settings)
    from django.test.utils import setup_test_environment, teardown_test_environment

    setup_test_environment()  # makes the template context visible to the tests
    yield folder
    teardown_test_environment()


@pytest.fixture
def client(site):
    from django.contrib.auth import get_user_model
    from django.test import Client
    from django.utils import timezone

    from xisobot.admin.models import Broadcast, Delivery, Payment, Plan, Subscriber

    for model in (Delivery, Broadcast, Payment, Plan, Subscriber, get_user_model()):
        model.objects.all().delete()
    now = timezone.now()
    for i in range(1, 6):
        Subscriber.objects.create(
            id=i, name=f"Odam {i}", username=f"u{i}", language="ru" if i == 1 else "uz-latn",
            created_at=now - timedelta(days=i * 10 - 10), last_seen_at=now, blocked_at=now if i == 5 else None,
        )  # fmt: skip
    return Client(HTTP_HOST="127.0.0.1")


@pytest.fixture
def owner(client):
    password = "juda-maxfiy-7"
    client.post("/setup/", {"username": "egasi", "password1": password, "password2": password})
    return client


def new(owner, **kw):
    r = owner.post("/broadcasts/new/", {"text": "Aksiya", "audience": "all"} | kw)
    assert r.status_code == 302, r.context["form"].errors
    from xisobot.admin.models import Broadcast

    return Broadcast.objects.latest("id")


def test_nothing_opens_without_a_login(client):
    for page in ("/", "/payments/", "/subscribers/1/", "/subscribers/", "/broadcasts/", "/broadcasts/new/", "/broadcasts/1/", "/broadcasts/1/photo/"):
        r = client.get(page)
        assert r.status_code == 302 and r.url.startswith("/login/")
    assert client.post("/broadcasts/1/send/").url.startswith("/login/")


def test_first_visit_creates_the_only_owner(client):
    from django.contrib.auth import get_user_model

    assert client.get("/login/").url == "/setup/"
    assert client.get("/setup/", REMOTE_ADDR="192.168.1.5").status_code == 403
    client.post("/setup/", {"username": "a", "password1": "123", "password2": "123"})
    assert not get_user_model().objects.exists()  # too weak
    for name in ("egasi", "begona"):
        client.post("/setup/", {"username": name, "password1": "juda-maxfiy-7", "password2": "juda-maxfiy-7"})
        client.get("/")
    assert [u.username for u in get_user_model().objects.all()] == ["egasi"]


def test_dashboard_counts(owner):
    count = owner.get("/").context["count"]
    assert (count["total"], count["reachable"], count["blocked"]) == (5, 4, 1)
    assert (count["today"], count["week"], count["month"]) == (1, 1, 3)
    assert sum(d["n"] for d in owner.get("/").context["chart"]["days"]) == 3


@pytest.mark.parametrize(
    ("query", "ids"),
    [("q=@u2", {2}), ("q=odam", {1, 2, 3, 4, 5}), ("q=3", {3}), ("state=blocked", {5}), ("language=ru", {1}), ("q=yoq", set()), ("page=x", {1, 2, 3, 4, 5})],
)
def test_subscriber_search(owner, query, ids):
    assert {p.id for p in owner.get("/subscribers/?" + query).context["people"]} == ids


@pytest.mark.parametrize(
    ("fields", "wrong"),
    [
        ({"text": ""}, "text"),
        ({"text": "x" * 4097}, "text"),
        ({"text": "🎄" * 513, "photo": True}, "text"),  # Telegram counts an emoji as two
        ({"photo": b"GIF89a"}, "photo"),
        ({"button_text": "Ochish"}, "button_url"),
        ({"button_text": "Ochish", "button_url": "javascript:alert(1)"}, "button_url"),
        ({"audience": "test"}, "audience"),
    ],
)
def test_bad_broadcasts_are_refused(owner, fields, wrong):
    from django.core.files.uploadedfile import SimpleUploadedFile

    if photo := fields.get("photo"):
        fields = fields | {"photo": SimpleUploadedFile("a.png", PNG if photo is True else photo)}
    r = owner.post("/broadcasts/new/", {"text": "Aksiya", "audience": "all"} | fields)
    assert r.status_code == 200 and wrong in r.context["form"].errors


def test_write_test_send_and_copy(owner, site):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from xisobot.admin.models import Broadcast

    b = new(owner, photo=SimpleUploadedFile("a.png", PNG), button_text="Ochish", button_url="example.uz")
    assert b.button_url == "https://example.uz" and (site / "media" / b.photo).read_bytes() == PNG
    page = owner.get(f"/broadcasts/{b.pk}/")
    assert page.context["recipients"] == 4 and b"Aksiya" in page.content
    assert owner.get(f"/broadcasts/{b.pk}/photo/").content == PNG

    owner.post(f"/broadcasts/{b.pk}/test/", {"user": ""})
    assert not Broadcast.objects.filter(audience="test").exists()
    owner.post(f"/broadcasts/{b.pk}/test/", {"user": "2"})
    test = Broadcast.objects.get(audience="test")
    assert (test.test_user_id, test.status, test.photo) == (2, "queued", b.photo)
    assert owner.get(f"/broadcasts/{b.pk}/").status_code == 200

    owner.post(f"/broadcasts/{b.pk}/send/")
    b.refresh_from_db()
    assert b.status == "queued" and b.send_at is None
    assert owner.get(f"/broadcasts/{b.pk}/edit/").url == f"/broadcasts/{b.pk}/"  # what was approved stays as it is
    owner.post(f"/broadcasts/{b.pk}/delete/")
    assert Broadcast.objects.filter(pk=b.pk).exists()
    copy = owner.post(f"/broadcasts/{b.pk}/copy/")
    assert Broadcast.objects.latest("id").status == "draft" and copy.url.endswith("/edit/")
    assert [x.pk for x in owner.get("/broadcasts/").context["broadcasts"]] == [Broadcast.objects.latest("id").pk, b.pk]


def test_schedule_and_recall(owner):
    from django.utils import timezone

    b = new(owner)
    r = owner.post(f"/broadcasts/{b.pk}/send/", {"send_at": "2020-01-01T10:00"})
    assert "Kelajakdagi" in r.content.decode()
    when = timezone.localtime() + timedelta(days=1)
    owner.post(f"/broadcasts/{b.pk}/send/", {"send_at": when.strftime("%Y-%m-%dT%H:%M")})
    b.refresh_from_db()
    assert b.status == "queued" and abs(b.send_at - when) < timedelta(minutes=1)
    owner.post(f"/broadcasts/{b.pk}/recall/")
    b.refresh_from_db()
    assert (b.status, b.send_at) == ("draft", None)


def test_changes_need_the_form_token(owner, site):
    from django.test import Client

    b = new(owner)
    strict = Client(HTTP_HOST="127.0.0.1", enforce_csrf_checks=True)
    strict.cookies = owner.cookies
    assert strict.post(f"/broadcasts/{b.pk}/send/").status_code == 403
    assert owner.get(f"/broadcasts/{b.pk}/send/").status_code == 405
    assert owner.get("/", HTTP_HOST="evil.example").status_code == 400


def test_expenses_are_not_readable_here(site):
    from xisobot.admin import models

    assert not hasattr(models, "Transaction") and "original_text" not in {f.name for f in models.Entry._meta.fields}
    assert sqlite3.connect(site / "x.db").execute("PRAGMA journal_mode").fetchone() == ("wal",)


@pytest.fixture
def settings_click(owner):
    from django.test import override_settings

    with override_settings(CLICK_READY=True):
        yield


def terms(**kw):
    return {"price": "30000", "period_days": "30", "trial_days": "3"} | kw


def test_price_and_paid_mode(owner, settings_click):
    from xisobot.admin.models import Plan

    assert owner.get("/payments/").context["n"] == {"": 5}
    r = owner.post("/payments/", terms(price="500", paid_mode="on"))
    assert "price" in r.context["form"].errors and not Plan.current().paid_mode
    owner.post("/payments/", terms(paid_mode="on"))
    plan = Plan.current()
    first = plan.enabled_at
    assert plan.paid_mode and plan.price == 30000 and first
    assert owner.get("/payments/").context["n"] == {"trial": 5}  # everyone gets the free days first
    owner.post("/payments/", terms())
    owner.post("/payments/", terms(paid_mode="on"))
    assert Plan.current().enabled_at == first


def test_who_pays(owner):
    from django.utils import timezone

    from xisobot.admin.models import Payment, Plan, Subscriber

    now = timezone.now()
    Plan.current()
    Plan.objects.update(paid_mode=True, price=30000, enabled_at=now - timedelta(days=90))
    owner.post("/subscribers/2/", {"days": "30", "amount": "30000"})
    owner.post("/subscribers/3/", {"days": "7", "amount": "0"})
    Payment.objects.create(user_id=4, amount=30000, days=30, method="click", status="prepared")  # never finished
    x = owner.get("/payments/").context
    assert x["n"] == {"trial": 1, "paying": 1, "gift": 1, "expired": 2}
    assert (x["money"]["total"], x["money"]["today"], x["money"]["people"], x["share"]) == (30000, 30000, 1, 33)
    assert [p.user_id for p in x["payments"]] == [3, 2]
    assert {p.id for p in owner.get("/subscribers/?state=expired").context["people"]} == {4, 5}
    owner.post("/subscribers/2/", {"days": "30", "amount": "30000"})  # added to what is left
    assert Subscriber.objects.get(pk=2).paid_until > now + timedelta(days=59)
    assert owner.post("/subscribers/2/", {"days": "0", "amount": "-5"}).status_code == 200
    assert "Yangi" not in owner.get("/subscribers/2/").content.decode() and owner.get("/subscribers/99/").status_code == 404


def test_states_agree_with_the_bot(owner):
    """The admin site counts with SQL what the bot decides in Python."""
    from django.utils import timezone

    from xisobot.admin.models import Plan, Subscriber
    from xisobot.admin.subscription import with_state
    from xisobot.billing import access

    now = timezone.now()
    Subscriber.objects.filter(pk=3).update(paid_until=now + timedelta(days=1))
    Subscriber.objects.filter(pk=4).update(paid_until=now - timedelta(days=1))
    plan = Plan.current()
    plan.paid_mode = True
    for enabled, trial in ((90, 3), (1, 3), (3, 3), (90, 0), (90, 15)):
        plan.enabled_at, plan.trial_days = now - timedelta(days=enabled), trial
        for p in with_state(Subscriber.objects.all(), plan):
            assert {"gift": "paid"}.get(p.state, p.state) == access(p, plan).state, (enabled, trial, p.pk)


def test_paid_mode_waits_for_click(owner):
    from xisobot.admin.models import Plan

    assert "Web App’da demo to‘lov oynasi" in owner.get("/payments/").content.decode()
    r = owner.post("/payments/", terms(paid_mode="on", demo="on"))
    assert "paid_mode" in r.context["form"].errors and "Avval Click" in r.content.decode() and not Plan.current().paid_mode
    owner.post("/payments/", terms(demo="on"))
    assert Plan.current().demo is True
    owner.post("/payments/", terms())
    assert Plan.current().demo is False
