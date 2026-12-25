"""Say many numbers in words and read them back. The parser may ask, but may never be wrong."""

import random

import pytest

from xisobot.amounts import find_amounts

UZ1 = " bir ikki uch to'rt besh olti yetti sakkiz to'qqiz".split(" ")
UZ10 = " o'n yigirma o'ttiz qirq ellik oltmish yetmish sakson to'qson".split(" ")
CY1 = " бир икки уч тўрт беш олти етти саккиз тўққиз".split(" ")
CY10 = " ўн йигирма ўттиз қирқ эллик олтмиш етмиш саксон тўқсон".split(" ")
RU1 = " один два три четыре пять шесть семь восемь девять".split(" ")
RU10 = " десять двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split(" ")
RU100 = " сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split(" ")
RU11 = "десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать".split()


def uz_group(n, ones, tens, hundred):
    h, rest = divmod(n, 100)
    return [w for w in ([ones[h], hundred] if h else []) + [tens[rest // 10], ones[rest % 10]] if w]


def ru_group(n, thousands=False):
    h, rest = divmod(n, 100)
    words = [RU100[h]]
    words += [RU11[rest - 10]] if 10 <= rest < 20 else [RU10[rest // 10], RU1[rest % 10]]
    if thousands:
        words = [{"один": "одна", "два": "две"}.get(w, w) for w in words]
    return [w for w in words if w]


def ru_scale(n, forms):
    if 10 < n % 100 < 20 or n % 10 in (0, 5, 6, 7, 8, 9):
        return forms[2]
    return forms[0] if n % 10 == 1 else forms[1]


def spoken(n, lang):
    millions, thousands, ones = n // 10**6, n // 1000 % 1000, n % 1000
    if lang == "ru":
        w = ru_group(millions) + [ru_scale(millions, ("миллион", "миллиона", "миллионов"))] if millions else []
        w += ru_group(thousands, True) + [ru_scale(thousands, ("тысяча", "тысячи", "тысяч"))] if thousands else []
        return " ".join([*w, *ru_group(ones), "сумов"])
    a, b, h, k, m, cur = (UZ1, UZ10, "yuz", "ming", "million", "so'm") if lang == "uz" else (CY1, CY10, "юз", "минг", "миллион", "сўм")
    w = uz_group(millions, a, b, h) + [m] if millions else []
    w += uz_group(thousands, a, b, h) + [k] if thousands else []
    return " ".join([*w, *uz_group(ones, a, b, h), cur])


@pytest.mark.parametrize("lang", ["uz", "uz-cyrl", "ru"])
def test_spoken_numbers(lang):
    rnd = random.Random(1)
    numbers = [t * 1000 for t in range(1, 1000)]
    numbers += [rnd.randrange(1, 10**6) * 1000 for _ in range(3000)]
    numbers += [rnd.randrange(1000, 10**9) for _ in range(3000)]
    asked = 0
    for n in numbers:
        text = spoken(n, lang)
        (m,) = find_amounts(text)
        assert m.value in (n, None), text
        if m.value is None:
            asked += 1
            assert n in m.candidates, text
    assert asked < 20  # only shapes like "two million five hundred" need a question
