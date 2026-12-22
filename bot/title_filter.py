"""Фільтр «Кориця»: чи згадано сервер у назві стріму.

Назва зводиться до маленьких кириличних літер без наголосів і повторів. Латиницю й цифри
читаємо двома способами: за виглядом (p це «р») і за звучанням (ts це «ц»). Далі досить
знайти корінь слова.
"""

import re
import unicodedata

# Після «кориц» не має йти прикметник (Корицький, корицевий), а після «корич» літера «н»
# (коричневий, коричний). Решта закінчень вільна: так проходять відмінки, пестливі форми
# й написання разом з іншим словом.
_KORYTSIA = re.compile(r"кори(?:ц(?!ь?к|ев)|ч(?!н))\w")

_REPEATS = re.compile(r"(\w)\1+")

_VOWELS = str.maketrans("іы", "ии")
_LOOKS = str.maketrans("ko0pi1u4", "коорииич")
_SOUNDS = {
    "ch": "ч",
    "ts": "ц",
    "tz": "ц",
    "c": "ц",
    "k": "к",
    "o": "о",
    "0": "о",
    "r": "р",
    "i": "и",
    "y": "и",
    "1": "и",
    "n": "н",
}
# Довші сполучення стоять у словнику першими, тому «ch» не розпадається на «c» і «h»
_SOUND = re.compile("|".join(_SOUNDS))


def mentions_korytsia(title: str) -> bool:
    """Чи згадано в назві стріму сервер «Кориця»."""
    text = _strip_marks(title).casefold().translate(_VOWELS)
    by_look = text.translate(_LOOKS)
    by_sound = _SOUND.sub(lambda match: _SOUNDS[match[0]], text)
    return any(_KORYTSIA.search(_REPEATS.sub(r"\1", reading)) for reading in (by_look, by_sound))


def _strip_marks(text: str) -> str:
    """Прибирає наголоси, невидимі символи й декоративні шрифти."""
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if unicodedata.category(char) not in ("Mn", "Cf")
    )
