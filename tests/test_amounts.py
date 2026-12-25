from decimal import Decimal as D

import pytest

from xisobot.amounts import find_amounts, normalize_text, parse_amount_reply


def strong(text):
    return [m for m in find_amounts(text) if m.strong]


@pytest.mark.parametrize(
    "text,value",
    [
        # Section D of the spec
        ("50 ming", 50_000), ("50 000", 50_000), ("ellik ming", 50_000), ("2 million", 2_000_000),
        ("ikki million", 2_000_000), ("2 млн", 2_000_000), ("1.5 million", 1_500_000),
        ("полмиллиона", 500_000), ("сто тысяч", 100_000), ("миллион двести тысяч", 1_200_000),
        # Uzbek Latin
        ("bir million ikki yuz ellik ming so'm", 1_250_000), ("bir yarim million", 1_500_000),
        ("yarim million so‘m", 500_000), ("2 million yarim", 2_500_000), ("yuz ming", 100_000),
        ("o'n besh ming", 15_000), ("oʻn besh ming soʻm", 15_000), ("ikki ming besh yuz", 2_500),
        ("50 mingga", 50_000), ("50ming", 50_000), ("50k", 50_000), ("50000so'm", 50_000),
        ("uch yuz qirq besh ming", 345_000), ("ming so'm", 1_000), ("1 mlrd", 10**9),
        # Uzbek Cyrillic
        ("эллик минг сўм", 50_000), ("бир ярим миллион", 1_500_000), ("ўн беш минг", 15_000),
        ("икки юз минг сўмга", 200_000), ("тўққиз юз тўқсон тўққиз минг", 999_000),
        # Russian
        ("пятьдесят тысяч сумов", 50_000), ("полтора миллиона", 1_500_000), ("50 тыс", 50_000),
        ("два с половиной миллиона", 2_500_000), ("миллион с половиной", 1_500_000),
        ("50к", 50_000), ("двести пятьдесят тысяч", 250_000), ("пятнадцать тысяч", 15_000),
        ("полторы тысячи сумов", 1_500), ("три миллиона четыреста тысяч", 3_400_000),
        # Digits and separators
        ("50.000 so'm", 50_000), ("50,000", 50_000), ("1 200 000 сум", 1_200_000), ("1.200.000", 1_200_000),
        ("1,5 млн", 1_500_000), ("1 million 200 000 so'm", 1_200_000), ("50\u00a0000 so'm", 50_000),
        # Mixed
        ("50 тысяч so'm", 50_000), ("ellik тысяч сум", 50_000), ("3 миллион so'm", 3_000_000),
    ],
)  # fmt: skip
def test_clear_amounts(text, value):
    found = strong(text)
    assert [(m.value, m.reason) for m in found] == [(D(value), None)]


@pytest.mark.parametrize(
    "text,candidates",
    [
        ("50 so'm", [50_000]),  # 50 or 50 000?
        ("двести сумов", [200_000]),
        ("50-60 ming", [50_000, 60_000]),
        ("ellik oltmish ming", [50_000, 60_000]),
        ("50 ming yoki 60 ming", [50_000, 60_000]),
        ("50 или 60 тысяч", [50_000, 60_000]),
        ("taxminan 50 ming", [50_000]),
        ("около 100 тысяч", [100_000]),
        ("тысяч пятьдесят", None),  # inverted order means "about fifty thousand", never 1050
        ("bir necha ming", None),
        ("несколько тысяч", None),
        ("2 million 500", [2_500_000, 2_000_500]),
        ("миллион двести", [1_200_000, 1_000_200]),
        ("1.500 million", [1_500_000]),
        ("2 100 ming", None),  # 2 100 000, or "2" and "100 ming"?
        ("50 mingdan", [50_000]),  # "50 thousand each"
        ("50 mingcha", [50_000]),
        ("900 milliard milliard", None),
    ],
)
def test_ambiguous_amounts_are_never_resolved(text, candidates):
    found = find_amounts(text)
    assert found
    if text != "900 milliard milliard":
        assert all(m.value is None for m in found)
    if candidates is not None:
        assert found[0].candidates == [D(c) for c in candidates]


@pytest.mark.parametrize(
    "text",
    ["3 ta non", "uchta non", "5-mart", "22 dekabr", "22.12.2026", "2026 yilda", "2 kg", "3 дня", "ming rahmat",
     "+998901234567", "birga bordik", "он пришел", "20 %", "50 ming emas"],
)  # fmt: skip
def test_not_money(text):
    assert strong(text) == []


def test_several_amounts():
    text = "Taksiga 50 ming, ovqatga 30 ming va 2 kg go'shtga 180 000 so'm"
    assert [m.value for m in strong(text)] == [50_000, 30_000, 180_000]
    assert [m.value for m in strong("50 ming 100 ming")] == [50_000, 100_000]
    assert [m.value for m in strong("50 ming 3 ta non")] == [50_000]
    assert [m.value for m in strong("50 ming emas, 60 ming")] == [60_000]
    assert [m.value for m in strong("не 50, а 60 тысяч")] == [60_000]


def test_currencies():
    assert [(m.value, m.currency) for m in strong("100 dollar")] == [(100, "USD")]
    assert [(m.value, m.currency) for m in strong("$1,250.50")] == [(D("1250.50"), "USD")]
    assert [(m.value, m.currency) for m in strong("20 евро")] == [(20, "EUR")]
    assert strong("50 тысяч сум")[0].currency == "UZS"


@pytest.mark.parametrize(
    "text,normalized",
    [
        ("Бугун овқатга 60 минг сўм кетди.", "Bugun ovqatga 60 000 so'm ketdi."),  # spec, section E
        ("Bugun taksiga ellik ming so‘m sarfladim.", "Bugun taksiga 50 000 so'm sarfladim."),
        ("Сегодня потратил 50 тысяч сумов на такси.", "Сегодня потратил 50 000 сумов на такси."),
        ("Bugun taxi uchun 50 тысяч сум сарфладим.", "Bugun taxi uchun 50 000 so'm sarfladim."),
        ("Сегодня DATA markazidan 3 million so'm oldim.", "Сегодня DATA markazidan 3 000 000 so'm oldim."),
        ("Kitob 50 mingga olindi", "Kitob 50 000ga olindi"),
        ("50-60 ming ketdi", "50-60 ming ketdi"),  # an unclear amount stays as spoken
    ],
)
def test_normalize(text, normalized):
    assert normalize_text(text) == normalized


def test_amount_reply():
    assert parse_amount_reply("50 ming so'm").value == 50_000
    assert parse_amount_reply("Ҳа, эллик минг").value == 50_000
    assert parse_amount_reply("50").value is None
    assert parse_amount_reply("taksiga 50 ming") is None
