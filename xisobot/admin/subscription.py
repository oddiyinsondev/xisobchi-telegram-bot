"""Who pays, who doesn't, and the price. The rules are those of xisobot/billing.py, written as database conditions."""

from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Count, Exists, OuterRef, Q, QuerySet, Sum, Value, When
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from .charts import daily, ring
from .forms import PlanForm
from .models import Payment, Plan, Subscriber

STATES = {"paying": "To‘lab ishlatmoqda", "gift": "Bepul berilgan", "trial": "Bepul sinovda", "expired": "To‘lamagan"}


def with_state(people: QuerySet, plan: Plan) -> QuerySet:
    """Add `state`: one of STATES, or an empty text while paid mode is off."""
    if not plan.paid_mode:
        return people.annotate(state=Value(""))
    now = timezone.now()
    newest = now - timedelta(days=plan.trial_days)
    trial = Q(created_at__gt=newest)
    if plan.enabled_at and plan.enabled_at > newest:
        trial = Q(pk__isnull=False)  # everyone's free days began when payments were switched on
    money = Exists(Payment.objects.filter(user=OuterRef("pk"), status="paid", amount__gt=0))
    return people.annotate(
        state=Case(When(Q(money, paid_until__gt=now), then=Value("paying")), When(paid_until__gt=now, then=Value("gift")),
                   When(trial, then=Value("trial")), default=Value("expired"))
    )  # fmt: skip


def count_states(plan: Plan) -> dict[str, int]:
    return dict(with_state(Subscriber.objects.all(), plan).values_list("state").annotate(n=Count("id")))


@login_required
def payments(request) -> HttpResponse:
    plan = Plan.current()
    form = PlanForm(request.POST or None, instance=plan)
    if request.method == "POST" and form.is_valid():
        plan = form.save(commit=False)
        if plan.paid_mode and not plan.enabled_at:
            plan.enabled_at = timezone.now()  # stays, so that switching off and on doesn't give everyone new free days
        plan.save()
        return redirect("payments")
    if form.errors:
        plan = Plan.current()  # show what is in force, not what was refused

    n = count_states(plan)
    states = ring([{"code": k, "name": v, "n": n.get(k, 0)} for k, v in STATES.items() if k != "gift" or n.get(k)])
    midnight = timezone.make_aware(datetime.combine(timezone.localdate(), datetime.min.time()))
    since = midnight - timedelta(days=29)
    received = Payment.objects.filter(status="paid", amount__gt=0)
    money = received.aggregate(
        total=Sum("amount", default=0), today=Sum("amount", filter=Q(paid_at__gte=midnight), default=0),
        month=Sum("amount", filter=Q(paid_at__gte=since), default=0), people=Count("user", distinct=True),
    )  # fmt: skip
    by_day = dict(received.filter(paid_at__gte=since).annotate(day=TruncDate("paid_at")).values_list("day").annotate(x=Sum("amount")))
    decided = money["people"] + n.get("expired", 0)
    # Someone who paid once and stopped is in both numbers, so count them once.
    decided -= with_state(Subscriber.objects.all(), plan).filter(state="expired", pk__in=received.values("user")).count()
    context = {
        "page": "payments", "plan": plan, "form": form, "click_ready": settings.CLICK_READY, "states": states, "n": n, "money": money,
        "total": sum(n.values()), "share": round(money["people"] / decided * 100) if decided else None, "chart": daily(by_day, 30),
        "payments": Paginator(Payment.objects.filter(status="paid").select_related("user").order_by("-paid_at", "-id"), 10).get_page(
            request.GET.get("page")
        ),
    }  # fmt: skip
    return render(request, "admin_site/payments.html", context)
