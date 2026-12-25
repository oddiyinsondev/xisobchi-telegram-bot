import pytest

from xisobot.language import cyrillic_to_latin, detect


@pytest.mark.parametrize(
    "text,lang,mixed",
    [
        ("Bugun taksiga 50 ming so'm sarfladim.", "uz-latn", False),
        ("Бугун таксига 50 минг сўм сарфладим.", "uz-cyrl", False),
        ("Сегодня потратил 50 тысяч сумов на такси.", "ru", False),
        ("Bugun taxi uchun 50 тысяч сум сарфладим.", "uz-latn", True),
        ("Сегодня DATA markazidan 3 million so'm oldim.", "uz-latn", True),
        ("ArdentSoft uchun 500 ming so‘m расход bo‘ldi.", "uz-latn", True),
        ("Ойлик тушди, 5 миллион", "uz-cyrl", False),
        ("получил зарплату", "ru", False),
        ("50 000", "unknown", False),
    ],
)
def test_detect(text, lang, mixed):
    d = detect(text)
    assert (d.lang, d.mixed) == (lang, mixed)


def test_transliteration():
    assert cyrillic_to_latin("Ўзбекистон, ғишт, қовун, ҳисоб, ер, поезд, Шаҳар") == (
        "O'zbekiston, g'isht, qovun, hisob, yer, poyezd, Shahar"
    )
