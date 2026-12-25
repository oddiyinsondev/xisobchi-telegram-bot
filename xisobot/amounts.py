"""Deterministic money parser for Uzbek (both scripts), Russian and mixed speech.

This is the safety net of the product: no amount reaches the database unless this parser
read the same number in the transcript, or the user typed or tapped it. Whenever a phrase has
more than one reasonable reading, `value` is None and `candidates` holds the readings to offer.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from .language import APOSTROPHES, RU, canonical, cyrillic_to_latin, detect, has_cyrillic, latinize_uzbek_words

UZS = "UZS"
MIN_UZS = Decimal(1000)  # below this, "50 so'm" almost always means 50 ming
MAX_AMOUNT = Decimal(10) ** 12
HALF = Decimal("0.5")

_UZ_NUM = {
    "bir": 1, "ikki": 2, "uch": 3, "to'rt": 4, "tort": 4, "besh": 5, "olti": 6, "yetti": 7,
    "sakkiz": 8, "to'qqiz": 9, "toqqiz": 9, "o'n": 10, "on": 10, "yigirma": 20, "o'ttiz": 30,
    "ottiz": 30, "qirq": 40, "ellik": 50, "oltmish": 60, "yetmish": 70, "sakson": 80,
    "to'qson": 90, "toqson": 90, "yuz": 100,
}  # fmt: skip
_RU_NUM = {
    "один": 1, "одна": 1, "одну": 1, "два": 2, "две": 2, "двух": 2, "три": 3, "трех": 3,
    "четыре": 4, "пять": 5, "пяти": 5, "шесть": 6, "шести": 6, "семь": 7, "семи": 7, "восемь": 8,
    "восьми": 8, "девять": 9, "девяти": 9, "десять": 10, "десяти": 10, "одиннадцать": 11,
    "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16,
    "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19, "двадцать": 20, "двадцати": 20,
    "тридцать": 30, "тридцати": 30, "сорок": 40, "сорока": 40, "пятьдесят": 50, "пятидесяти": 50,
    "шестьдесят": 60, "шестидесяти": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
    "сто": 100, "ста": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500,
    "шестьсот": 600, "семьсот": 700, "восемьсот": 800, "девятьсот": 900,
}  # fmt: skip
_UZ_SCALE = {
    "ming": 10**3, "million": 10**6, "milion": 10**6, "mln": 10**6, "milyon": 10**6,
    "milliard": 10**9, "mlrd": 10**9,
}  # fmt: skip
_RU_SCALE = {
    "тысяча": 10**3, "тысячи": 10**3, "тысячу": 10**3, "тысяч": 10**3, "тыс": 10**3, "тыща": 10**3,
    "тыщи": 10**3, "тыщ": 10**3, "тыщу": 10**3, "миллион": 10**6, "миллиона": 10**6,
    "миллионов": 10**6, "млн": 10**6, "лям": 10**6, "ляма": 10**6, "лямов": 10**6,
    "миллиард": 10**9, "миллиарда": 10**9, "миллиардов": 10**9, "млрд": 10**9,
}  # fmt: skip
_PLURAL_SCALE = {"тысяч", "тыщ", "миллионов", "лямов", "миллиардов", "тысячи", "миллиона", "ляма"}
_UZ_CUR = {
    "so'm": UZS, "som": UZS, "sum": UZS, "so'": UZS, "uzs": UZS, "dollar": "USD", "usd": "USD",
    "yevro": "EUR", "evro": "EUR", "euro": "EUR", "eur": "EUR", "rubl": "RUB", "rub": "RUB",
}  # fmt: skip
_RU_CUR = {
    "сум": UZS, "сума": UZS, "сумов": UZS, "сумы": UZS, "суммов": UZS, "сом": UZS, "сомов": UZS,
    "доллар": "USD", "доллара": "USD", "долларов": "USD", "бакс": "USD", "бакса": "USD",
    "баксов": "USD", "евро": "EUR", "рубль": "RUB", "рубля": "RUB", "рублей": "RUB", "руб": "RUB",
}  # fmt: skip
_SYMBOL = {"$": "USD", "€": "EUR", "₽": "RUB"}
_SUFFIXES = ("lariga", "larga", "gacha", "larni", "lardan", "likka", "lik", "ning", "dan", "cha", "ga", "ka", "qa", "ni", "da", "ta")
_UNITS_UZ = set(
    """ta dona kg kilo kilogramm gramm gr litr l metr m km kun soat minut daqiqa oy hafta yil marta
    nafar kishi foiz xona qavat""".split()
)
_UNITS_RU = set(
    """штук штуки штука шт кг кило килограмм килограмма г грамм литр литра литров л м метр метра
    метров км день дня дней час часа часов минут минуты неделя недели недель месяц месяца месяцев
    год года году лет раз раза человек человека процент процента процентов числа""".split()
)
_MONTHS = tuple(
    """yanvar fevral mart aprel may iyun iyul avgust sentabr sentyabr oktabr oktyabr noyabr dekabr
    январ феврал март апрел мая май июн июл август сентябр октябр ноябр декабр""".split()
)
_APPROX_BEFORE = {
    "taxminan", "tahminan", "qariyb", "chamasi", "necha", "salkam", "около", "примерно", "почти",
    "приблизительно", "порядка", "несколько", "более", "больше", "менее", "меньше",
}  # fmt: skip
_APPROX_AFTER = {"atrofida", "yaqin", "chamasi"}
_OR = {"yoki", "или", "до", "-", "–", "—"}

_TOKEN = re.compile(
    r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+(?:[.,]\d+)*"
    rf"|[^\W\d_]+(?:[{APOSTROPHES}][^\W\d_]+)*[{APOSTROPHES}]?|\S"
)


@dataclass
class Mention:
    start: int
    end: int
    text: str
    value: Decimal | None
    currency: str | None
    strong: bool
    reason: str | None = None
    candidates: list[Decimal] = field(default_factory=list)
    tail: str = ""  # Uzbek case ending on a scale word: "50 mingga" -> "ga"
    currency_text: str = ""

    @property
    def clear(self) -> bool:
        return self.value is not None


@dataclass
class _Tok:
    text: str
    start: int
    end: int
    kind: str  # num, unit, scale, half, cur, word
    value: Decimal | None = None
    currency: str | None = None
    grouped: bool = False
    suffix: str = ""
    raw: str = ""  # canonical original
    latin: str = ""  # Latin form for Uzbek lookups


def _number(text: str) -> tuple[Decimal, bool] | None:
    """Return (value, uses_thousand_groups), or None for dates such as 22.12.2026."""
    if re.search(r"\s", text):
        return Decimal(re.sub(r"\s", "", text)), True
    parts = re.split(r"[.,]", text)
    if len(parts) == 1:
        return Decimal(text), False
    seps = re.findall(r"[.,]", text)
    groups_ok = len(parts[0]) <= 3 and all(len(p) == 3 for p in parts[1:]) and parts[0] != "0"
    if groups_ok and len(set(seps)) == 1:
        return Decimal("".join(parts)), True
    if len(parts) == 2:
        return Decimal(".".join(parts)), False
    head_ok = len(parts[0]) <= 3 and all(len(p) == 3 for p in parts[1:-1])
    if head_ok and len(set(seps[:-1])) == 1 and seps[-1] != seps[0]:
        return Decimal("".join(parts[:-1]) + "." + parts[-1]), True
    return None


def _uz_lookup(latin: str, table: dict[str, object]) -> tuple[str, str] | None:
    if latin in table:
        return latin, ""
    for suffix in _SUFFIXES:
        stem = latin[: -len(suffix)]
        # "birga" is "together", not "to one".
        if latin.endswith(suffix) and stem in table and stem != "bir":
            return stem, suffix
    return None


def _classify(tok: _Tok) -> None:
    raw, latin = tok.raw, tok.latin
    cyr = has_cyrillic(raw)
    if raw in _SYMBOL:
        tok.kind, tok.currency = "cur", _SYMBOL[raw]
        return
    if cyr:
        plain = raw.replace("ё", "е")
        if plain in _RU_NUM:
            tok.kind, tok.value = "unit", Decimal(_RU_NUM[plain])
            return
        if plain in _RU_SCALE:
            tok.kind, tok.value = "scale", Decimal(_RU_SCALE[plain])
            return
        if plain in _RU_CUR:
            tok.kind, tok.currency = "cur", _RU_CUR[plain]
            return
        if plain in ("полтора", "полторы"):
            tok.kind, tok.value = "unit", Decimal("1.5")
            return
        if plain == "пол":
            tok.kind = "half"
            return
        if plain.startswith("пол") and plain[3:] in _RU_SCALE:
            tok.kind, tok.value = "halfscale", Decimal(_RU_SCALE[plain[3:]]) / 2
            return
        if raw in ("он", "она"):  # Russian "he", not Uzbek "ten"
            return
    if latin == "yarim":
        tok.kind = "half"
        return
    for table, kind in ((_UZ_NUM, "unit"), (_UZ_SCALE, "scale"), (_UZ_CUR, "cur")):
        hit = _uz_lookup(latin, table)
        if hit:
            tok.kind, tok.suffix = kind, hit[1]
            if kind == "cur":
                tok.currency = _UZ_CUR[hit[0]]
            else:
                tok.value = Decimal(table[hit[0]])
            return


def _tokenize(text: str) -> list[_Tok]:
    toks: list[_Tok] = []
    for m in _TOKEN.finditer(text):
        t = _Tok(m.group(), m.start(), m.end(), "word")
        if t.text[0].isdigit():
            num = _number(t.text)
            if num:
                t.kind, (t.value, t.grouped) = "num", num
            else:
                t.kind = "date"
        else:
            t.raw = canonical(t.text)
            t.latin = cyrillic_to_latin(t.raw) if has_cyrillic(t.raw) else t.raw
            glued = bool(toks) and toks[-1].kind == "num" and toks[-1].end == t.start
            if t.raw in ("k", "к") and glued:
                t.kind, t.value = "scale", Decimal(1000)
            else:
                _classify(t)
        toks.append(t)
    return toks


def _is_unit(tok: _Tok) -> bool:
    if tok.text == "%":
        return True
    if tok.raw in _UNITS_RU or tok.raw.startswith(_MONTHS) or tok.latin.startswith(_MONTHS):
        return True
    return _uz_lookup(tok.latin, dict.fromkeys(_UNITS_UZ, 1)) is not None if tok.latin else False


def _tier(v: Decimal) -> int:
    return 3 if v >= 100 else 2 if v == 10 or v >= 20 else 1


def _read(toks: list[_Tok], i: int) -> tuple[Mention, int] | None:
    """Read the longest number phrase starting at token i."""
    start = i
    total = Decimal(0)
    last_scale: Decimal | None = None
    cur: Decimal | None = None
    cur_tok: _Tok | None = None  # set when cur came from digits
    tier = 9
    mark = i  # index just after the last scale word
    reason: str | None = None
    candidates: list[Decimal] = []
    tail = ""
    implicit = False

    def flag(why: str, *options: Decimal) -> None:
        nonlocal reason
        reason = reason or why
        candidates.extend(options)

    while i < len(toks):
        t = toks[i]
        if t.kind == "num":
            if cur is not None:
                break
            cur, cur_tok, tier = t.value, t, 0
        elif t.kind == "unit":
            if cur is None:
                cur, cur_tok, tier = t.value, None, _tier(t.value) if t.value == int(t.value) else 0
            elif cur_tok is not None:
                break
            elif t.value == 100 and 1 <= cur <= 9 and tier == 1:
                cur, tier = cur * 100, 3
            elif _tier(t.value) < tier:
                cur, tier = cur + t.value, _tier(t.value)
            else:
                break
            if t.suffix:
                tail = t.suffix
                i += 1
                break
        elif t.kind == "half":
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            if cur is not None:
                cur, tier = cur + HALF, 0
            elif last_scale is not None and not (nxt and nxt.kind == "scale"):
                total += last_scale / 2
                i += 1
                mark = i
                break
            elif nxt and nxt.kind == "scale":
                cur, tier = HALF, 0
            else:
                break
        elif t.raw == "с" and i + 1 < len(toks) and toks[i + 1].raw == "половиной" and i > start:
            if cur is not None:
                cur, tier = cur + HALF, 0
            else:
                total += last_scale / 2
                mark = i + 2
            i += 1
        elif t.kind == "halfscale":
            if cur is not None or last_scale is not None:
                break
            total, last_scale, mark = t.value, t.value * 2, i + 1
        elif t.kind == "scale":
            if last_scale is not None and t.value >= last_scale:
                break
            if cur is None:
                implicit = last_scale is None
                if t.raw in _PLURAL_SCALE:  # "тысяч пятьдесят" means "about fifty thousand"
                    flag("approx")
                cur = Decimal(1)
            elif cur_tok is not None and cur_tok.grouped:
                as_decimal = re.sub(r"[.,]", ".", cur_tok.text)
                if as_decimal.count(".") == 1:
                    flag("grouping", Decimal(as_decimal) * t.value)
                else:
                    flag("grouping")
            total += cur * t.value
            cur, cur_tok, tier, last_scale, mark = None, None, 9, t.value, i + 1
            if t.suffix:
                tail = t.suffix
                i += 1
                break
        else:
            break
        i += 1

    if cur is None and last_scale is None:
        return None

    def currency_at(j: int) -> _Tok | None:
        return toks[j] if j < len(toks) and toks[j].kind == "cur" else None

    def unit_at(j: int) -> bool:
        if j < len(toks) and toks[j].text == "-":
            j += 1
        if j < len(toks) and toks[j].latin.startswith("oyli") and total + (cur or 0) >= 1000:
            return False  # "3 million oylik" is a salary, "3 oylik kurs" a length
        return j < len(toks) and _is_unit(toks[j])

    # A small number after a scale: "2 million 500", "50 ming 3 ta non", "ikki ming besh yuz".
    if cur is not None and last_scale is not None:
        has_cur = currency_at(i) is not None
        next_amount = i < len(toks) and toks[i].kind == "scale"  # "50 ming 100 ming"
        if next_amount or unit_at(i) or tail == "ta" or cur >= last_scale or (cur < 100 and not has_cur):
            i, cur = mark, None
            if tail == "ta":
                tail = ""
        elif last_scale >= 10**6 and cur < 1000:
            flag("remainder", total + cur * 1000, total + cur)
        elif not has_cur and cur_tok is not None and cur < 1000:
            flag("remainder", total + cur)
    value = total + (cur or 0)
    end = toks[i - 1].end

    cur_token = currency_at(i)
    currency_text = ""
    currency = None
    begin = toks[start].start
    if cur_token:
        currency, end, currency_text = cur_token.currency, cur_token.end, cur_token.text
        if cur_token.suffix == "dan":
            flag("each", value)
        i += 1
    elif start and toks[start - 1].text in _SYMBOL:
        currency, begin, currency_text = _SYMBOL[toks[start - 1].text], toks[start - 1].start, toks[start - 1].text

    if tail == "ta" or (currency is None and unit_at(i)):
        return Mention(begin, end, "", None, None, False, "quantity"), i
    if tail == "dan":
        flag("each", value)
    if tail in ("cha", "gacha"):
        flag("approx", value)

    digits = toks[start].kind == "num" and last_scale is None
    contiguous_long = digits and not toks[start].grouped and value >= 10**8
    year = digits and not toks[start].grouped and 1990 <= value <= 2100
    strong = currency is not None or (last_scale is not None and not (implicit and cur is None and value in (10**3, 10**6, 10**9)))
    strong = strong or (digits and value >= 1000 and not contiguous_long and not year)

    before = [t.raw for t in toks[max(0, start - 2) : start]]
    if set(before) & _APPROX_BEFORE or before[-2:] == ["-", "то"]:
        flag("approx", value)
    if i < len(toks) and toks[i].latin in _APPROX_AFTER:
        flag("approx", value)
    if currency in (None, UZS) and value < MIN_UZS:
        flag("small", *([value * 1000] if value >= 1 else []))
    if value <= 0 or value > MAX_AMOUNT:
        flag("range")
        candidates.clear()
    if not strong and reason is None:
        flag("weak", value)

    unique = list(dict.fromkeys(candidates))
    return Mention(begin, end, "", None if reason else value, currency, strong, reason, unique, tail, currency_text), i


def find_amounts(text: str) -> list[Mention]:
    """Every money mention in order. Quantities, dates and negated amounts are left out."""
    toks = _tokenize(text)
    found: list[tuple[Mention, int, int]] = []
    i = 0
    while i < len(toks):
        if toks[i].kind in ("num", "unit", "scale", "half", "halfscale"):
            hit = _read(toks, i)
            if hit:
                mention, j = hit
                j = max(j, i + 1)
                negated = (i and toks[i - 1].raw == "не") or (j < len(toks) and toks[j].latin == "emas")
                if mention.reason != "quantity" and not negated:
                    mention.text = text[mention.start : mention.end]
                    found.append((mention, i, j))
                i = j
                continue
        i += 1

    # "50-60 ming", "50 ming yoki 60 ming", "50 60 тысяч": one amount with two readings.
    out: list[tuple[Mention, int, int]] = []
    for m, i, j in found:
        if out:
            prev, pi, pj = out[-1]
            between = [t.raw or t.text for t in toks[pj:i]]
            joined = bool(between) and all(b in _OR for b in between)
            bare = not prev.strong and not between
            if (joined or bare) and m.strong:
                options = [prev.value] if prev.value is not None else []
                scale = next((t.value for t in toks[i:j] if t.kind == "scale"), None)
                if not options and scale and prev.reason in ("small", "weak"):
                    options = [prev.candidates[0] / 1000 * scale] if prev.reason == "small" and prev.candidates else []
                options += [m.value] if m.value is not None else m.candidates
                out[-1] = (
                    Mention(prev.start, m.end, text[prev.start : m.end], None, m.currency or prev.currency, True, "range", list(dict.fromkeys(options))),
                    pi,
                    j,
                )
                continue
        out.append((m, i, j))
    return [m for m, _, _ in out]


def parse_amount_reply(text: str, currency: str = UZS) -> Mention | None:
    """Parse a message that contains an amount and nothing else, such as "50 ming so'm".

    `currency` is assumed when the message names none: a bare "50" is fine for dollars but not for so'm.
    """
    text = text.strip(" .!\n")
    mentions = find_amounts(text)
    if currency != UZS and len(mentions) == 1 and mentions[0].currency is None:
        text = f"{text} {currency.lower()}"
        mentions = find_amounts(text)
    if len(mentions) != 1:
        return None
    m = mentions[0]
    rest = canonical(text[: m.start] + " " + text[m.end :])
    words = re.findall(r"[^\W\d_]+", rest)
    return m if all(w in _FILLER for w in words) and not re.search(r"\d", rest) else None


_FILLER = {"ha", "ҳа", "да", "to'g'ri", "yo'q", "йўқ", "нет", "jami", "жами", "всего", "это", "bu", "бу", "edi", "эди", "было"}


def format_number(value: Decimal) -> str:
    value = value.normalize()
    s = f"{value:,.2f}" if value != value.to_integral_value() else f"{value:,.0f}"
    return s.replace(",", " ")


def normalize_text(text: str) -> str:
    """Uzbek words in Latin script, clear amounts as digits. No other word changes."""
    dominant = detect(text).lang
    out, pos = [], 0
    for m in find_amounts(text):
        if not (m.clear and m.strong):
            continue
        out.append(latinize_uzbek_words(text[pos : m.start], dominant))
        number = format_number(m.value) + m.tail
        if m.currency_text in _SYMBOL:
            out.append(number + " " + m.currency_text)
        elif m.currency == UZS and m.currency_text and dominant != RU:
            hit = _uz_lookup(cyrillic_to_latin(canonical(m.currency_text)), _UZ_CUR)
            out.append(f"{number} so'm{hit[1] if hit else ''}")
        elif m.currency_text:
            out.append(f"{number} {latinize_uzbek_words(m.currency_text, dominant)}")
        else:
            out.append(number)
        pos = m.end
    out.append(latinize_uzbek_words(text[pos:], dominant))
    return "".join(out)
