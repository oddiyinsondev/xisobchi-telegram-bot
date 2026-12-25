"""Script conversion and language detection for Uzbek (Latin/Cyrillic) and Russian text."""

import re
from collections import Counter
from dataclasses import dataclass

UZ_LATN = "uz-latn"
UZ_CYRL = "uz-cyrl"
RU = "ru"
UNKNOWN = "unknown"
LANGS = (UZ_LATN, UZ_CYRL, RU)

APOSTROPHES = "'’‘ʻʼ`´"
WORD_RE = re.compile(rf"[^\W\d_]+(?:[{APOSTROPHES}][^\W\d_]+)*[{APOSTROPHES}]?")

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "'", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'",
    "ҳ": "h",
}  # fmt: skip
_CYR_VOWELS = set("аеёиоуўэюя")


def has_cyrillic(text: str) -> bool:
    return any("а" <= c <= "я" or c in "ёўқғҳ" for c in text.lower())


def cyrillic_to_latin(text: str) -> str:
    """Uzbek Cyrillic to Uzbek Latin. Non-Cyrillic characters pass through."""
    out: list[str] = []
    for i, ch in enumerate(text):
        low = ch.lower()
        if low not in _CYR:
            out.append(ch)
            continue
        prev = text[i - 1].lower() if i else ""
        lat = _CYR[low]
        if low == "е" and (not prev.isalpha() or prev in _CYR_VOWELS or prev in "ъь"):
            lat = "ye"
        if ch.isupper():
            nxt = text[i + 1] if i + 1 < len(text) else ""
            whole_word_upper = nxt.isupper() or (not nxt.isalpha() and prev and text[i - 1].isupper())
            lat = lat.upper() if whole_word_upper else lat[:1].upper() + lat[1:]
        out.append(lat)
    return "".join(out)


def canonical(word: str) -> str:
    """Lower-case with one apostrophe style, so that so‘m, soʻm and so'm compare equal."""
    return re.sub(f"[{APOSTROPHES}]", "'", word.lower())


_UZ_WORDS = set(
    """bugun kecha ertalab kechqurun men biz sen siz u va ham uchun bilan edi bo'ldi ketdi oldim oldik
    berdim berdik sarfladim sarfladik to'ladim to'ladik tushdi keldi kirim chiqim xarajat daromad
    ovqat ovqatga taksi taksiga bozor bozordan bozorga dorixona dori uy uyga ijara oylik maosh non go'sht
    kiyim kommunal internet telefon do'kon do'kondan yana keyin hammasi jami qarz pul pulim emas yo'q
    ha yoki kerak ishdan markaz markazidan sotib qildim xarid benzin yoqilg'i mijoz mijozdan ming
    million yarim so'm bir ikki uch to'rt besh olti yetti sakkiz to'qqiz o'n yigirma o'ttiz qirq ellik
    oltmish yetmish sakson to'qson yuz taxminan""".split()
)
_RU_WORDS = set(
    """сегодня вчера позавчера я мы он она и в на за из от до для с со по у к не нет да или это
    потратил потратила потратили заплатил заплатила получил получила получили купил купила купили
    расход расходы доход приход зарплата такси еда еду обед продукты аптека аптеке лекарства
    квартира квартиру аренда аренду бензин ушло отдал отдала взял взяла перевел перевела рынок рынке
    книга книгу дорога услуга ещё еще потом затем также всего итого тысяч тысяча тысячи тысячу тыс
    миллион миллиона миллионов млн сум сумов сума пол полтора половиной долг клиента клиент""".split()
)
_NEUTRAL = set(
    """ming million mln milliard mlrd so'm som sum sumov ming тысяч тысяча тысячи тысячу тыс миллион
    миллиона миллионов млн миллиард сум сумов сума сўм сом минг такси taksi internet telefon""".split()
)
_UZ_SUFFIX = re.compile(r".{3,}(dim|dik|dingiz|ning|dan|lar|larga|imga|imdan|lik|moqda|yapti|ga|di)$")
_RU_ENDING = re.compile(r".{2,}(ил|ал|ел|ила|ала|или|али|ть|ться|ов|ев|ый|ий|ая|ого|ому|ние|ция|цию|ку|ок)$")


def word_language(word: str) -> str:
    low = canonical(word)
    if has_cyrillic(low):
        if any(c in low for c in "ўқғҳ"):
            return UZ_CYRL
        if any(c in low for c in "ыщ") or low in _RU_WORDS:
            return RU
        latin = cyrillic_to_latin(low)
        if latin in _UZ_WORDS or (len(low) > 5 and _UZ_SUFFIX.match(latin)):
            return UZ_CYRL
        return RU if _RU_ENDING.match(low) else UNKNOWN
    if low in _UZ_WORDS or "o'" in low or "g'" in low or _UZ_SUFFIX.match(low):
        return UZ_LATN
    return UNKNOWN


@dataclass(frozen=True)
class Detected:
    lang: str
    mixed: bool


def detect(text: str) -> Detected:
    words = WORD_RE.findall(text)
    tagged = [(w, word_language(w)) for w in words]
    known = [t for w, t in tagged if t != UNKNOWN and canonical(w) not in _NEUTRAL]
    every = [t for _, t in tagged if t != UNKNOWN]
    votes = known or every
    if not votes:
        return Detected(UNKNOWN, False)
    counts = Counter(votes)
    uz = counts[UZ_LATN] + counts[UZ_CYRL]
    ru = counts[RU]
    # Both languages put the finite verb late, so the last known word breaks a tie.
    if ru > uz or (ru == uz and votes[-1] == RU):
        lang = RU
    elif counts[UZ_CYRL] > counts[UZ_LATN]:
        lang = UZ_CYRL
    else:
        lang = UZ_LATN
    return Detected(lang, len(set(votes)) > 1)


def latinize_uzbek_words(text: str, dominant: str) -> str:
    """Write Uzbek words in Latin script and leave Russian words exactly as they were."""

    def one(m: re.Match[str]) -> str:
        word = m.group()
        if not has_cyrillic(word):
            return re.sub(f"[{APOSTROPHES}]", "'", word)
        lang = word_language(word)
        if lang == UNKNOWN:
            lang = RU if dominant == RU else UZ_CYRL
        return cyrillic_to_latin(word) if lang == UZ_CYRL else word

    return WORD_RE.sub(one, text)
