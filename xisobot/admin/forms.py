from django import forms
from django.conf import settings
from django.utils import timezone

from .models import Broadcast, Plan

MAX_PHOTO = 10 * 1024 * 1024  # Telegram's limit for photos
SIGNATURES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png"}


class BroadcastForm(forms.Form):
    text = forms.CharField(label="Matn", required=False, strip=True, widget=forms.Textarea(attrs={"rows": 8, "maxlength": 4096}))
    photo = forms.FileField(label="Rasm", required=False, widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png"}))
    remove_photo = forms.BooleanField(label="Rasmni olib tashlash", required=False)
    button_text = forms.CharField(label="Tugma yozuvi", required=False, max_length=64)
    button_url = forms.URLField(
        label="Tugma havolasi", required=False, assume_scheme="https", max_length=1000,
        widget=forms.TextInput(attrs={"inputmode": "url", "placeholder": "https://"}),  # a browser would insist on the https://
    )  # fmt: skip
    audience = forms.ChoiceField(label="Kimga", choices=list(Broadcast.AUDIENCES.items()))

    def __init__(self, *args, has_photo: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_photo = has_photo
        self.fields["button_url"].error_messages["invalid"] = "Havola noto‘g‘ri. Masalan: https://example.uz"

    def clean_photo(self):
        photo = self.cleaned_data["photo"]
        if photo:
            if photo.size > MAX_PHOTO:
                raise forms.ValidationError("Rasm 10 MB dan oshmasin.")
            start = photo.read(8)
            photo.seek(0)
            self.extension = next((e for s, e in SIGNATURES.items() if start.startswith(s)), None)
            if not self.extension:
                raise forms.ValidationError("Faqat JPG yoki PNG rasm yuklang.")
        return photo

    def clean(self):
        data = super().clean()
        photo = data.get("photo") or (self.has_photo and not data.get("remove_photo"))
        # Telegram counts UTF-16 units, so an emoji is two.
        length = len(data.get("text", "").encode("utf-16-le")) // 2
        if not length and not photo and "photo" not in self.errors:
            self.add_error("text", "Matn yozing yoki rasm yuklang.")
        limit = 1024 if photo else 4096
        if length > limit:
            self.add_error("text", f"Matn {limit} belgidan oshmasin" + (" (rasm bilan)." if photo else "."))
        if bool(data.get("button_text")) != bool(data.get("button_url")) and "button_url" not in self.errors:
            self.add_error("button_url" if data.get("button_text") else "button_text", "Tugma uchun yozuv ham, havola ham kerak.")
        return data


class PlanForm(forms.ModelForm):
    class Meta:
        model = Plan
        fields = ("paid_mode", "price", "period_days", "trial_days", "demo")

    price = forms.DecimalField(min_value=0, max_value=100_000_000, decimal_places=0)
    period_days = forms.IntegerField(min_value=1, max_value=3650)
    trial_days = forms.IntegerField(min_value=0, max_value=365)
    demo = forms.BooleanField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["price"] = int(self.initial["price"])  # 30000, not 30000.00
        self.initial["demo"] = self.initial["demo"] is not False

    def clean(self):
        data = super().clean()
        if data.get("paid_mode") and "price" in data and data["price"] < 1000:
            self.add_error("price", "Pullik rejim uchun kamida 1 000 so‘m narx qo‘ying.")
        if data.get("paid_mode") and not settings.CLICK_READY:
            self.add_error("paid_mode", "Avval Click’ni ulang: hozir hech kim to‘lay olmaydi va bot ular uchun yopilib qoladi.")
        return data


class ExtendForm(forms.Form):
    days = forms.IntegerField(min_value=1, max_value=3650, initial=30)
    amount = forms.DecimalField(min_value=0, max_value=100_000_000, decimal_places=0, initial=0)


class SendForm(forms.Form):
    send_at = forms.DateTimeField(required=False, input_formats=["%Y-%m-%dT%H:%M"])

    def clean_send_at(self):
        value = self.cleaned_data["send_at"]
        if value and value <= timezone.now():
            raise forms.ValidationError("Kelajakdagi vaqtni tanlang.")
        return value
