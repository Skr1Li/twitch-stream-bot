"""Фільтр за словом: чи є в назві стріму задане слово в будь-якій формі.

Назва читається кирилицею, а зі слова складаються його відмінки й пестливі форми.
Словника тут немає, лише правила, тому винятки з них (серце, але сердечко) людина
додає ще одним словом.
"""

import re
import unicodedata
from collections.abc import Iterable
from functools import cache
from itertools import groupby, pairwise

# Латинські літери й цифри всередині кириличного слова: на що вони схожі
_LOOKS = str.maketrans("abcehiklmnoptuwxy01346", "авсенікімпортишхуоізчб")

# Слово латиницею: як воно звучить. Дві літери лишаються неоднозначними:
# h це «г» або «х», а j (так читаються i, j та y) це «и», «і» або «й»
_SOUNDS = {
    **{"sh": "ш", "ch": "ч", "cz": "ч", "zh": "ж", "kh": "х", "ts": "ц", "tz": "ц", "x": "кс"},
    **dict(zip("abcdefgijklmnopqrstuvwyz0134", "абцдефгjjклмнопкрстуввjзоjеч", strict=True)),
}
_SOUND = re.compile("|".join(_SOUNDS))
_SAME = str.maketrans({"ы": "и", "э": "е", "ґ": "г", "ь": "", "ъ": ""})

_LETTER, _DIGIT = r"[^\W\d_]", r"\d"
_TOKEN = re.compile(rf"{_DIGIT}+|{_LETTER}+")
# Від першої літери до останньої: цифри всередині слова замінюють літери, а скраю це числа
_WORD = re.compile(rf"{_LETTER}(?:[^\W_]*{_LETTER})?")
_CYRILLIC = re.compile("[а-яєіґ]")
_APOSTROPHE = re.compile("['’‘`](?=[яюєіЯЮЄІ])")
_STRETCHED = re.compile(rf"({_LETTER})\1{{3,}}")
# Подвоєна приголосна у слові, прочитаному з латиниці
_DOUBLED = re.compile(r"([БВГДЖЗКЛМНПРСТФХЦЧШH])\1+")

# Межі слів, написаних разом: ПолуницяРП, РППолуниця, ПОЛУНИЦЯRP
_LOWER, _UPPER = "a-zа-яєіґ", "A-ZА-ЯЄІҐ"
_CAMEL = rf"(?<=[{_LOWER}])(?=[{_UPPER}])|(?<=[{_UPPER}])(?=[{_UPPER}][{_LOWER}])"
_SCRIPTS = "(?<=[a-zA-Z])(?=[а-яА-ЯєЄіІґҐ])|(?<=[а-яА-ЯєЄіІґҐ])(?=[a-zA-Z])"

_VOWELS = "аеєиіjоуюя"
# Як ще можуть записати літеру. Латинське ia це «я» і тоді, коли i вже прочитано як «і»
_SPELLINGS = {
    "я": "(?:я|j+а|(?<=j)а)",
    "ю": "(?:ю|j+у|(?<=j)у)",
    "є": "(?:[еє]|j+е)",
    "е": "[еє]",
    "и": "[иіj]",
    "і": "[иіj]",
    "й": "[йj]",
    "j": "[иійj]",
    "щ": "(?:щ|шч)",
    "г": "[гh]",
    "х": "[хh]",
    "h": "[гхh]",
}
_SOFT = {"а": "я", "у": "ю", "е": "є"}
# На що змінюється остання приголосна перед «і» та перед «е» чи «к»: рука, руці, ручка
_BEFORE_I = {"г": "з", "к": "ц", "х": "с"}
_BEFORE_E = {"г": "ж", "к": "ч", "х": "ш", "ц": "ч"}


def parse_words(text: str) -> tuple[str, ...]:
    """Слова й вислови через кому. Пропускає те, у чому немає ні літер, ні цифр."""
    words = (" ".join(part.split()).strip(" \"'«»„“”") for part in text.split(","))
    return tuple(word for word in words if _tokens(word))


def mentions_any(title: str, words: Iterable[str]) -> bool:
    """Чи є в назві стріму хоч одне зі слів у будь-якій формі."""
    text = _plain(title)
    apart = re.sub(f"{_CAMEL}|{_SCRIPTS}", " ", text)
    # Латиницею приголосну часто подвоюють: Одеса, але Odessa
    readings = [_DOUBLED.sub(r"\1", _read(version)) for version in (text, apart)]
    return any(_pattern(word).search(reading) for word in words for reading in readings)


# Як читається текст


def _plain(text: str) -> str:
    """Прибирає наголоси, невидимі символи, декоративні шрифти й апострофи."""
    chars = unicodedata.normalize("NFKD", text).replace("ʼ", "'")
    # Знак \u0306 відрізняє «й» від «и»
    kept = (c for c in chars if c == "\u0306" or unicodedata.category(c) not in ("Mn", "Cf"))
    return _APOSTROPHE.sub("", unicodedata.normalize("NFC", "".join(kept)))


def _read(text: str) -> str:
    """Читає текст кирилицею. Слова, написані латиницею, стають великими літерами."""
    # Довгий ряд однакових літер вкорочуємо, бо на ньому регулярний вираз працює секундами
    return _STRETCHED.sub(r"\1\1\1", _WORD.sub(_read_word, text))


def _read_word(match: re.Match[str]) -> str:
    word = match[0].casefold()
    if _CYRILLIC.search(word):
        return word.translate(_LOOKS).translate(_SAME)
    return _SOUND.sub(lambda sound: _SOUNDS[sound[0]], word).upper()


def _tokens(phrase: str) -> list[str]:
    """Слова й числа, з яких складається вислів."""
    return _TOKEN.findall(_read(re.sub(_CAMEL, " ", _plain(phrase))))


# Як слово стає регулярним виразом


@cache
def _pattern(phrase: str) -> re.Pattern[str]:
    tokens = _tokens(phrase)
    before, after = (_DIGIT if tokens[edge].isdigit() else _LETTER for edge in (0, -1))
    words = _forms(tokens[0])
    for previous, token in pairwise(tokens):
        # Полуниця РП пишуть і разом, але 1.20 це не 120
        gap = "+" if previous.isdigit() and token.isdigit() else "*"
        words += rf"[\W_]{gap}{_forms(token)}"
    # У хештегу «на» пишуть разом зі словом: #наполуниці
    return re.compile(rf"(?:(?<!{before})|(?i:(?<=#на))){words}(?!{after})")


def _forms(token: str) -> str:
    """Слово в усіх формах. Одразу за ним може стояти «РП»."""
    if token.isdigit():
        return token
    word, latin = token.lower(), token.isupper()
    single = _DOUBLED.sub(r"\1", token.upper()).lower()
    spellings = [word]
    if latin:
        # Odessa це Одесса або Одеса, а ia це «іа» або «я»: Діана, Яна
        spellings.append(single)
        spellings += [re.sub("j+([ауе])", lambda ia: _SOFT[ia[1]], name) for name in spellings]
    in_cyrillic = [form for name in dict.fromkeys(spellings) for form in _inflected(name)]
    # Латиницею відмінюється лише довге українське слово: Rusty це не Rust, а kite не «кіт»
    in_latin = [_letters(single)] if latin or len(word) < 5 else _inflected(single)
    return f"(?:{'|'.join(in_cyrillic)}|{'|'.join(in_latin).upper()})(?:рп|РП)?"


def _inflected(word: str) -> list[str]:
    """Саме слово, його відмінки й пестливі форми."""
    forms = [_letters(word)]
    if len(word) < 3 or word[-1] in "ую":  # шоу, меню
        return forms
    if word[-1] == "й":
        return forms + _ending_in_j(word)
    if word[-1] in _VOWELS:
        return forms + _ending_in_vowel(word)
    return forms + _ending_in_consonant(word)


def _ending_in_j(word: str) -> list[str]:
    """Герой, героя. Бій, бою. Темний, темного."""
    forms = [_letters(word[:-1]) + _AFTER_J]
    if word[-2] == "і":
        forms.append(_letters(word[:-2] + "о") + _AFTER_J)
    if word[-2] in "иі" and len(word) > 3:
        forms.append(_letters(word[:-2]) + _ADJECTIVE)
    return forms


def _ending_in_vowel(word: str) -> list[str]:
    """Полуниця, полуниці, полуничка. Казка, казок, казочка."""
    stem = word[:-1]
    start, last = stem[:-1], stem[-1]
    forms = _declined(stem, _AFTER_VOWEL, feminine=word[-1] in "ая")
    if last in _VOWELS:
        return forms
    after_consonant = start[-1] not in _VOWELS
    # Без закінчення: книг, полуниць. Але не «маск» від «маска», бо там з'явиться «о»: масок
    if len(stem) > (4 if after_consonant else 3):
        forms.append(_letters(stem))
    if len(stem) > 3:
        small = _BEFORE_E.get(last, last)
        forms.append(_letters(start + small) + _SMALL_AFTER_VOWEL)
        if after_consonant:
            for vowel in "ое":
                forms.append(_letters(start + vowel + last))
                forms.append(_letters(start + vowel + small) + _SMALL_AFTER_VOWEL)
    if word[-1] in "иіj" and len(stem) > 2:  # танки, танк, танчик
        forms += [_letters(stem), *_ending_in_consonant(stem)]
    return forms


def _ending_in_consonant(word: str) -> list[str]:
    """Козак, козаки, козачок."""
    last = word[-1]
    forms = [_letters(word + last + "ю")]  # ніч, ніччю
    for stem in _stems(word):
        forms += _declined(stem, _AFTER_CONSONANT, feminine=False)
        if len(word) > 3:
            small = stem[:-1] + _BEFORE_E.get(last, last)
            forms.append(_letters(small) + _SMALL_AFTER_CONSONANT)
    return forms


def _stems(word: str) -> list[str]:
    """Основа слова на приголосну в інших відмінках: острів, острова; кіт, кота; кубок, кубка."""
    start, vowel, last = word[:-2], word[-2], word[-1]
    stems = [word]
    if vowel == "і":
        if start[-1] not in _VOWELS:
            stems.append(f"{start}о{last}")
        if any(letter in _VOWELS for letter in start):
            stems.append(f"{start}е{last}")
    elif vowel in "ое" and last in "кцлнр" and len(start) > 1:  # але город, а не горд-
        stems.append(start + last)
    return stems


def _declined(stem: str, endings: str, *, feminine: bool) -> list[str]:
    """Основа із закінченнями. Її остання літера може змінитися: рука, руці; козак, козаче."""
    start, last = stem[:-1], stem[-1]
    forms = [_letters(stem) + endings]
    # Казка, у казці. Але танк, у танку: «танці» це інше слово
    if last in _BEFORE_I and (feminine or last != "к" or start[-1] in _VOWELS):
        forms.append(_letters(start + _BEFORE_I[last] + "і"))
    if last in _BEFORE_E:
        forms.append(_letters(start + _BEFORE_E[last] + "е"))
    return forms


def _letters(word: str) -> str:
    """Літери слова одна за одною. Їх можуть розтягнути, але «н» і «нн» це різні слова."""
    pattern = ""
    for letter, run in groupby(word):
        spelling = _SPELLINGS.get(letter, letter)
        if letter in _VOWELS:
            pattern += f"(?:{spelling})+"
        elif len(list(run)) > 1:
            pattern += f"{letter}{{2,}}"
        else:
            pattern += f"(?:{letter}{{3,}}|{spelling})"
    return pattern


def _any_of(endings: str) -> str:
    return f"(?:{'|'.join(map(_letters, endings.split()))})"


# Закінчення. Тут, як і в прочитаній назві, «ї» записано як «і», а м'якого знака немає.
# Однакові для _letters літери не повторюються: «и» це ще й «і», а «є» ще й «е»
_AFTER_VOWEL = _any_of(
    "а я и у ю о е ою єю ой ей оі ій ом ем ого ому им их ими ам ям ами ями ах ях ів й"
)
_AFTER_CONSONANT = _any_of("а я и у ю е ом ем ові еві ів ов ей ам ям ами ями ах ях")
_AFTER_J = _any_of("я ю и є єм єві ів ям ями ях")
_ADJECTIVE = _any_of("ого ому им ими их оі а я у ю ою и є")
# Полуничка, полуничечка, полуниченька, у полуничці, віконце
_SMALL_AFTER_VOWEL = rf"(?:[ое]+[чн])?[кц]{_AFTER_VOWEL}"
# Дружок, дружочок, дружочка, козаченько, ведмедик, танчик
_SMALL_AFTER_CONSONANT = rf"(?:[ое]+(?:ч[ое]*|н)?|ч?[иіj]+)к(?:о+|{_AFTER_CONSONANT})?"
