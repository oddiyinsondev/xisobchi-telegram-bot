"""The bot's tables, as far as the admin site needs them. The columns are defined in xisobot/db.py.

What people spend is not here on purpose: the owner sees how many records there are, not what is in them.
"""

from django.db import models
from django.utils import timezone

AVATARS = 6  # colors in admin.css
LANGUAGES = {"uz-latn": "O‘zbekcha (lotin)", "uz-cyrl": "O‘zbekcha (kirill)", "ru": "Ruscha"}


class Subscriber(models.Model):
    id = models.BigIntegerField(primary_key=True)
    language = models.CharField(max_length=8, null=True)
    name = models.TextField(null=True)
    username = models.CharField(max_length=64, null=True)
    created_at = models.DateTimeField()
    last_seen_at = models.DateTimeField(null=True)
    blocked_at = models.DateTimeField(null=True)
    paid_until = models.DateTimeField(null=True)

    class Meta:
        managed = False
        db_table = "users"

    def __str__(self) -> str:
        return self.name or (f"@{self.username}" if self.username else f"ID {self.id}")

    @property
    def letter(self) -> str:
        return next((c for c in str(self) if c.isalnum()), "?").upper()

    @property
    def color(self) -> int:
        return self.id % AVATARS

    @property
    def language_name(self) -> str:
        return LANGUAGES.get(self.language, "tanlanmagan")


class Plan(models.Model):
    id = models.IntegerField(primary_key=True)
    paid_mode = models.BooleanField(default=False)
    price = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    period_days = models.IntegerField(default=30)
    trial_days = models.IntegerField(default=3)
    demo = models.BooleanField(null=True)
    enabled_at = models.DateTimeField(null=True)

    class Meta:
        managed = False
        db_table = "plan"

    @classmethod
    def current(cls) -> "Plan":
        return cls.objects.get_or_create(pk=1)[0]


class Payment(models.Model):
    METHODS = {"click": "Click", "manual": "Qo‘lda"}

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(Subscriber, models.DO_NOTHING, related_name="payments")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    days = models.IntegerField()
    method = models.CharField(max_length=10)
    status = models.CharField(max_length=10)
    click_trans_id = models.BigIntegerField(null=True)
    created_at = models.DateTimeField(default=timezone.now)
    paid_at = models.DateTimeField(null=True)

    class Meta:
        managed = False
        db_table = "payments"

    @property
    def method_name(self) -> str:
        return self.METHODS.get(self.method, self.method)


class Entry(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(Subscriber, models.DO_NOTHING, related_name="entries")
    source = models.CharField(max_length=8)
    status = models.CharField(max_length=10)
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "entries"


class Broadcast(models.Model):
    AUDIENCES = {"all": "Barcha obunachilar"} | {k: f"Faqat: {v}" for k, v in LANGUAGES.items()}
    STATUSES = {"draft": "Qoralama", "queued": "Navbatda", "sending": "Yuborilmoqda", "done": "Yuborildi", "stopped": "To‘xtatilgan"}

    id = models.BigAutoField(primary_key=True)
    text = models.TextField(blank=True)
    photo = models.CharField(max_length=100, null=True)
    photo_file_id = models.TextField(null=True)
    button_text = models.CharField(max_length=64, null=True)
    button_url = models.TextField(null=True)
    audience = models.CharField(max_length=10, default="all")
    test_user_id = models.BigIntegerField(null=True)
    status = models.CharField(max_length=10, default="draft")
    send_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        managed = False
        db_table = "broadcasts"

    @property
    def audience_name(self) -> str:
        return self.AUDIENCES.get(self.audience, "Sinov")

    @property
    def status_name(self) -> str:
        return "Rejalashtirilgan" if self.status == "queued" and self.send_at else self.STATUSES[self.status]

    def recipients(self) -> int:
        """How many people would get it now. Mirrors `audience` in xisobot/broadcast.py."""
        people = Subscriber.objects.filter(blocked_at=None)
        return (people if self.audience == "all" else people.filter(language=self.audience)).count()


class Delivery(models.Model):
    id = models.BigAutoField(primary_key=True)
    broadcast = models.ForeignKey(Broadcast, models.DO_NOTHING, related_name="deliveries")
    user = models.ForeignKey(Subscriber, models.DO_NOTHING, related_name="+")
    status = models.CharField(max_length=10)
    error = models.TextField(null=True)

    class Meta:
        managed = False
        db_table = "deliveries"
