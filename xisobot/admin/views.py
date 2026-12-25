import ipaddress
import mimetypes
import secrets
from datetime import datetime, timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import BaseUserCreationForm
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .charts import daily, ring
from .forms import BroadcastForm, ExtendForm, SendForm
from .models import LANGUAGES, Broadcast, Entry, Payment, Plan, Subscriber
from .subscription import STATES, count_states, with_state

PERIODS = (7, 30, 90)


# --- signing in -----------------------------------------------------------------------------------


class SetupForm(BaseUserCreationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, label in (("username", "Login"), ("password1", "Parol"), ("password2", "Parolni takrorlang")):
            self.fields[name].label = label
        self.fields["password1"].help_text = "Kamida 8 belgi, faqat raqamlardan iborat bo‘lmasin."
        self.fields["username"].help_text = self.fields["password2"].help_text = ""


class Login(LoginView):
    template_name = "admin_site/login.html"
    redirect_authenticated_user = True

    def dispatch(self, request, *args, **kwargs):
        if not get_user_model().objects.exists():
            return redirect("setup")
        return super().dispatch(request, *args, **kwargs)


def setup(request) -> HttpResponse:
    """The owner chooses a login on the first visit. Only from the bot's own computer, and only once."""
    if not ipaddress.ip_address(request.META["REMOTE_ADDR"]).is_loopback:
        return HttpResponseForbidden("Only on the computer that runs the bot.")
    if get_user_model().objects.exists():
        return redirect("login")
    form = SetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("dashboard")
    return render(request, "admin_site/login.html", {"form": form, "setup": True})


# --- subscribers ----------------------------------------------------------------------------------


@login_required
@require_GET
def dashboard(request) -> HttpResponse:
    chosen = request.GET.get("days", "")
    length = int(chosen) if chosen in map(str, PERIODS) else 30
    now = timezone.now()
    today = timezone.localdate()
    midnight = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    since = midnight - timedelta(days=length - 1)
    count = Subscriber.objects.aggregate(
        total=Count("id"),
        reachable=Count("id", filter=Q(blocked_at=None)),
        today=Count("id", filter=Q(created_at__gte=midnight)),
        week=Count("id", filter=Q(created_at__gte=midnight - timedelta(days=6))),
        month=Count("id", filter=Q(created_at__gte=midnight - timedelta(days=29))),
        joined=Count("id", filter=Q(created_at__gte=since)),
        joined_before=Count("id", filter=Q(created_at__gte=since - timedelta(days=length), created_at__lt=since)),
        active_day=Count("id", filter=Q(last_seen_at__gte=now - timedelta(days=1))),
        active_week=Count("id", filter=Q(last_seen_at__gte=now - timedelta(days=7))),
        active_month=Count("id", filter=Q(last_seen_at__gte=now - timedelta(days=30))),
    )
    count["blocked"] = count["total"] - count["reachable"]
    joined = dict(
        Subscriber.objects.filter(created_at__gte=since)
        .annotate(day=TruncDate("created_at")).values_list("day").annotate(n=Count("id"))
    )  # fmt: skip
    entries = Entry.objects.filter(created_at__gte=since).aggregate(
        voice=Count("id", filter=Q(source="voice")), text=Count("id", filter=Q(source="text")), saved=Count("id", filter=Q(status="confirmed"))
    )
    by_language = dict(Subscriber.objects.values_list("language").annotate(n=Count("id")))
    languages = [{"code": code, "name": name, "n": by_language.get(code, 0)} for code, name in LANGUAGES.items()]
    if by_language.get(None):
        languages.append({"code": "none", "name": "Hali tanlamagan", "n": by_language[None]})
    activity = [
        {"name": name, "n": n, "share": round(n / count["total"] * 100) if count["total"] else 0}
        for name, n in (("24 soatda", count["active_day"]), ("7 kunda", count["active_week"]), ("30 kunda", count["active_month"]))
    ]
    context = {
        "page": "dashboard", "count": count, "plan": (plan := Plan.current()), "n": count_states(plan), "chart": daily(joined, length), "entries": entries, "languages": ring(languages), "latest": Subscriber.objects.order_by("-created_at")[:5],
        "periods": PERIODS, "length": length, "activity": activity,
    }  # fmt: skip
    return render(request, "admin_site/dashboard.html", context)


@login_required
@require_GET
def subscribers(request) -> HttpResponse:
    q, state, language = (request.GET.get(k, "").strip() for k in ("q", "state", "language"))
    plan = Plan.current()
    people = with_state(Subscriber.objects.all(), plan).annotate(records=Count("entries", filter=Q(entries__status="confirmed")))
    if q:
        found = Q(name__icontains=q) | Q(username__icontains=q.removeprefix("@"))
        if q.isdecimal() and len(q) < 19:
            found |= Q(id=int(q))
        people = people.filter(found)
    if state in ("active", "blocked"):
        people = people.filter(blocked_at__isnull=state == "active")
    if state in STATES and plan.paid_mode:
        people = people.filter(state=state)
    if language in LANGUAGES:
        people = people.filter(language=language)
    listed = Paginator(people.order_by("-created_at", "id"), 50).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    context = {
        "page": "subscribers", "people": listed, "q": q, "state": state, "language": language, "languages": LANGUAGES,
        "query": query.urlencode(), "plan": plan, "states": STATES,
    }  # fmt: skip
    return render(request, "admin_site/subscribers.html", context)


@login_required
def person(request, pk: int) -> HttpResponse:
    """One subscriber: payments, and days that the owner adds, for cash or as a gift."""
    plan = Plan.current()
    p = get_object_or_404(with_state(Subscriber.objects.all(), plan), pk=pk)
    form = ExtendForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        now = timezone.now()
        with transaction.atomic():
            p = Subscriber.objects.select_for_update().get(pk=pk)
            Payment.objects.create(user=p, amount=form.cleaned_data["amount"], days=form.cleaned_data["days"], method="manual", status="paid", paid_at=now)
            trial_end = max(p.created_at, plan.enabled_at or p.created_at) + timedelta(days=plan.trial_days)
            p.paid_until = max(now, trial_end, p.paid_until or now) + timedelta(days=form.cleaned_data["days"])
            p.save(update_fields=["paid_until"])
        return redirect("person", pk)
    context = {
        "page": "subscribers", "p": p, "plan": plan, "form": form, "state_name": STATES.get(p.state), "now": timezone.now(),
        "payments": p.payments.filter(status="paid").order_by("-paid_at"), "records": p.entries.filter(status="confirmed").count(),
    }  # fmt: skip
    return render(request, "admin_site/person_page.html", context)


# --- broadcasts -----------------------------------------------------------------------------------


def _broadcast_totals() -> dict:
    n = Broadcast.objects.exclude(audience="test").aggregate(
        finished=Count("id", filter=Q(status="done"), distinct=True), sent=Count("deliveries", filter=Q(deliveries__status="sent"))
    )
    return n | {"planned": Broadcast.objects.filter(status="queued").exclude(audience="test").count()}


def _counts(b: Broadcast) -> dict:
    n = dict(b.deliveries.values_list("status").annotate(n=Count("id")))
    total = sum(n.values())
    waiting = n.get("waiting", 0) + n.get("sending", 0)
    return {
        "total": total, "sent": n.get("sent", 0), "blocked": n.get("blocked", 0), "failed": n.get("failed", 0), "waiting": waiting,
        "percent": round((total - waiting) / total * 100) if total else 0,
    }  # fmt: skip


@login_required
@require_GET
def broadcasts(request) -> HttpResponse:
    listed = Paginator(
        Broadcast.objects.exclude(audience="test")
        .annotate(sent=Count("deliveries", filter=Q(deliveries__status="sent")), total=Count("deliveries"))
        .order_by("-id"),
        30,
    ).get_page(request.GET.get("page"))
    return render(request, "admin_site/broadcasts.html", {"page": "broadcasts", "broadcasts": listed, "sum": _broadcast_totals()})


@login_required
def edit(request, pk: int | None = None) -> HttpResponse:
    b = get_object_or_404(Broadcast.objects.exclude(audience="test"), pk=pk) if pk else Broadcast()
    if b.status != "draft":
        return redirect("broadcast", b.pk)
    initial = {k: getattr(b, k) for k in ("text", "button_text", "button_url", "audience")}
    form = BroadcastForm(request.POST or None, request.FILES or None, initial=initial, has_photo=bool(b.photo))
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        b.text, b.audience = data["text"].replace("\r\n", "\n"), data["audience"]
        b.button_text, b.button_url = data["button_text"] or None, data["button_url"] or None
        if data["photo"]:
            settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
            b.photo, b.photo_file_id = secrets.token_hex(12) + form.extension, None
            with open(settings.MEDIA_ROOT / b.photo, "wb") as f:
                for chunk in data["photo"].chunks():
                    f.write(chunk)
        elif data["remove_photo"]:
            b.photo = b.photo_file_id = None
        b.save(update_fields=["text", "photo", "photo_file_id", "button_text", "button_url", "audience"] if pk else None)
        return redirect("broadcast", b.pk)
    return render(request, "admin_site/edit.html", {"page": "broadcasts", "form": form, "b": b})


def _detail(request, b: Broadcast, form: forms.Form | None = None) -> HttpResponse:
    testers = Subscriber.objects.filter(blocked_at=None).order_by("-last_seen_at", "id")[:100] if b.status == "draft" else []
    test = None
    if last_test := request.session.get(f"test_{b.pk}"):
        test = Broadcast.objects.filter(pk=last_test).first()
    context = {
        "page": "broadcasts", "b": b, "form": form or SendForm(), "recipients": b.recipients() if b.status in ("draft", "queued") else 0,
        "n": _counts(b), "testers": testers, "tester": request.session.get("tester"), "test": test,
        "test_result": test.deliveries.first() if test else None,
        "errors": b.deliveries.filter(status="failed").values("error").annotate(n=Count("id")).order_by("-n")[:5],
    }  # fmt: skip
    return render(request, "admin_site/broadcast.html", context)


@login_required
@require_GET
def broadcast(request, pk: int) -> HttpResponse:
    return _detail(request, get_object_or_404(Broadcast.objects.exclude(audience="test"), pk=pk))


@login_required
@require_POST
def act(request, pk: int, action: str) -> HttpResponse:
    b = get_object_or_404(Broadcast.objects.exclude(audience="test"), pk=pk)
    this = Broadcast.objects.filter(pk=pk)  # each change checks the status again, so that two clicks count once
    if action == "send":
        form = SendForm(request.POST)
        if not form.is_valid():
            return _detail(request, b, form)
        this.filter(status="draft").update(status="queued", send_at=form.cleaned_data["send_at"])
    elif action == "test":
        person = Subscriber.objects.filter(pk=request.POST.get("user") if request.POST.get("user", "").isdecimal() else None).first()
        if person and b.status == "draft":
            fields = ("text", "photo", "photo_file_id", "button_text", "button_url")
            test = Broadcast.objects.create(
                audience="test", test_user_id=person.id, status="queued", **{f: getattr(b, f) for f in fields}
            )  # fmt: skip
            request.session["tester"], request.session[f"test_{pk}"] = person.id, test.pk
    elif action == "recall":  # a scheduled one, back to draft
        this.filter(status="queued").update(status="draft", send_at=None)
    elif action == "stop":
        this.filter(status="sending").update(status="stopped", finished_at=timezone.now())
    elif action == "copy":
        fields = ("text", "photo", "photo_file_id", "button_text", "button_url", "audience")
        return redirect("broadcast_edit", Broadcast.objects.create(**{f: getattr(b, f) for f in fields}).pk)
    elif action == "delete":
        this.filter(status="draft").delete()
        return redirect("broadcasts")
    else:
        raise Http404
    return redirect("broadcast", pk)


@login_required
@require_GET
def progress(request, pk: int) -> JsonResponse:
    b = get_object_or_404(Broadcast, pk=pk)
    return JsonResponse(_counts(b) | {"status": b.status})


@login_required
@require_GET
def photo(request, pk: int) -> HttpResponse:
    b = get_object_or_404(Broadcast, pk=pk)
    if not b.photo or not (settings.MEDIA_ROOT / b.photo).is_file():
        raise Http404
    return HttpResponse((settings.MEDIA_ROOT / b.photo).read_bytes(), content_type=mimetypes.guess_type(b.photo)[0])
