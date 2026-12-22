"""Усі тексти бота. Усе, що прийшло з Twitch або від людини, екранується тут."""

from collections.abc import Iterable, Sequence
from html import escape

from bot.access import Role
from bot.models import LiveStream, Setting, Settings, Streamer

_MAX_MESSAGE = 4096
# Довшої назви стріму на Twitch не буває, тож довше не цитуємо
_MAX_QUOTE = 140

# Сповіщення

WATCH = "Дивитися стрім"
GAME = "Гра"


def on_air(name: str) -> str:
    return f"🔴 {name} в ефірі"


# Ролі

_ROLES = {Role.ADMIN: "адмін", Role.MODERATOR: "модератор", Role.GUEST: "гість"}


def start(telegram_id: int, role: Role) -> str:
    text = f"Ваш Telegram ID: <code>{telegram_id}</code>\nРоль: {_ROLES[role]}"
    if role is Role.GUEST:
        text += "\n\nЩоб керувати ботом, надішліть цей ID адміну."
    return text


def refusal(needed: Role) -> str:
    if needed is Role.ADMIN:
        return "Це може робити лише адмін."
    return "Це можуть робити лише адмін і модератори."


# Стрімери

ADD_USAGE = (
    "Напишіть нік або посилання на канал, наприклад:\n"
    "<code>/add olenka_ua</code>\n"
    "<code>/add https://www.twitch.tv/olenka_ua</code>"
)
REMOVE_USAGE = "Напишіть нік, наприклад:\n<code>/remove olenka_ua</code>"
ADD_TWITCH_DOWN = (
    "Twitch зараз не відповідає, тому нікого не додано. Спробуйте ще раз за кілька хвилин."
)
LIST_EMPTY = "Список порожній. Щоб додати стрімера, напишіть, наприклад:\n/add olenka_ua"


def not_a_channel(text: str, usage: str) -> str:
    return f"{_quote(text)} не схоже на нік чи посилання на канал Twitch.\n\n{usage}"


def no_such_channel(login: str) -> str:
    return f"Каналу {_quote(login)} на Twitch немає. Перевірте нік.\n\n{ADD_USAGE}"


def added(streamer: Streamer) -> str:
    return f"Додано: {_channel(streamer)}"


def already_added(streamer: Streamer) -> str:
    return f"{_channel(streamer)} уже є в списку.\nЩоб прибрати: /remove {escape(streamer.login)}"


def removed(streamers: Iterable[Streamer]) -> str:
    return f"Прибрано: {', '.join(map(_channel, streamers))}"


def not_in_list(login: str) -> str:
    return f"{_quote(login)} немає в списку. Хто в ньому є, покаже /list"


def streamers(live: Sequence[LiveStream], offline: Sequence[Streamer]) -> str:
    """Список, у якому спершу ті, хто в ефірі."""
    parts = []
    if live:
        parts.append(_list(f"🔴 В ефірі: {len(live)}", map(_live, live)))
    else:
        parts.append("Зараз ніхто не в ефірі")
    if offline:
        parts.append(_list(f"Не в ефірі: {len(offline)}", map(_channel, offline)))
    return "\n\n".join(parts)


def streamers_without_twitch(everyone: Sequence[Streamer]) -> str:
    return "Twitch зараз не відповідає, тому не видно, хто в ефірі.\n\n" + _list(
        f"У списку: {len(everyone)}", map(_channel, everyone)
    )


# Фільтр

FILTER_USAGE = (
    "Щоб задати слово, напишіть, наприклад:\n"
    "<code>/filter полуниця</code>\n"
    "Кілька слів або висловів розділяйте комою:\n"
    "<code>/filter Minecraft, майнкрафт</code>\n"
    "Нові слова замінюють попередні."
)
FILTER_NEEDS_LETTERS = f"У слові для фільтра мають бути літери або цифри.\n\n{FILTER_USAGE}"
MAX_FILTER = 1000
FILTER_TOO_LONG = f"Задовго: усі слова разом мають вміститися в {MAX_FILTER} символів."
FILTER_NEEDS_WORD = "Спершу задайте слово, наприклад: /filter полуниця"
CHECK_USAGE = "Напишіть назву стріму, наприклад:\n<code>/check Граємо до ранку</code>"

_NO_WORD = "Слова для фільтра ще немає, тому в Discord ідуть сповіщення про всі стріми."


def filter_state(settings: Settings) -> str:
    """Що фільтр робить зараз і як це змінити."""
    if settings.active_words:
        text = (
            "У Discord ідуть лише стріми, у назві яких є:\n"
            f"{_either(settings.active_words)}\n\nНе фільтрувати: /settings"
        )
    elif settings.filter_words:
        text = (
            "Фільтр вимкнено, тому в Discord ідуть сповіщення про всі стріми.\n"
            f"Увімкнути: /settings\n\nСлова фільтра:\n{_either(settings.filter_words)}"
        )
    else:
        text = _NO_WORD
    return f"{text}\n\n{FILTER_USAGE}"


def filter_saved(words: Sequence[str]) -> str:
    return (
        f"Готово. У Discord ітимуть лише стріми, у назві яких є:\n{_either(words)}\n\n"
        "Перевірити назву: /check\nНе фільтрувати: /settings"
    )


def check(title: str, settings: Settings, *, passes: bool) -> str:
    if not settings.filter_words:
        return f"{_quote(title)}\n{_NO_WORD}\n\nСлово задає адмін: /filter"
    result = "✅ Назва пройде фільтр" if passes else "❌ Назва не пройде фільтр"
    text = f"{_quote(title)}\n{result}"
    if not settings.word_filter:
        text += "\n\nЗараз фільтр вимкнено, тому на назви бот не зважає."
    return text


# Налаштування

_SETTINGS = {
    Setting.TELEGRAM: "Telegram",
    Setting.DISCORD: "Discord",
    Setting.WORD_FILTER: "Фільтр за словом",
}


def settings(filter_words: Sequence[str]) -> str:
    if filter_words:
        about_filter = (
            "Фільтр діє лише в Discord: лишає стріми, у назві яких є\n"
            f"{_either(filter_words)}\n\nЗмінити слова: /filter"
        )
    else:
        about_filter = f"{_NO_WORD}\nЗадати слово: <code>/filter полуниця</code>"
    return f"Сповіщення про стріми. Натисніть, щоб увімкнути або вимкнути.\n\n{about_filter}"


def setting_button(setting: Setting, *, enabled: bool) -> str:
    return f"{'✅' if enabled else '❌'} {_SETTINGS[setting]}"


def setting_changed(setting: Setting, *, enabled: bool) -> str:
    return f"{_SETTINGS[setting]} {'увімкнено' if enabled else 'вимкнено'}"


# Модератори


def moderator_usage(command: str) -> str:
    return (
        f"Потрібен числовий Telegram ID, наприклад:\n<code>/{command} 123456789</code>\n\n"
        "Свій ID людина побачить, якщо напише цьому боту /start."
    )


def moderator_added(telegram_id: int) -> str:
    return f"{_person(telegram_id)} тепер модератор."


def already_moderator(telegram_id: int) -> str:
    return f"{_person(telegram_id)} уже модератор."


def already_admin(telegram_id: int) -> str:
    return f"{_person(telegram_id)} уже адмін і має всі права."


def moderator_removed(telegram_id: int) -> str:
    return f"{_person(telegram_id)} більше не модератор."


def not_a_moderator(telegram_id: int) -> str:
    return f"{_person(telegram_id)} немає серед модераторів. Хто є, покаже /mods"


def moderators(telegram_ids: Sequence[int]) -> str:
    if not telegram_ids:
        return "Модераторів немає. Щоб додати, напишіть, наприклад:\n/addmod 123456789"
    return _list(f"Модератори: {len(telegram_ids)}", map(_person, telegram_ids))


# Спільне


def split(text: str) -> list[str]:
    """Ділить довгий текст на повідомлення, не розриваючи рядків."""
    parts = [""]
    for line in text.splitlines(keepends=True):
        if len(parts[-1]) + len(line) > _MAX_MESSAGE:
            parts.append("")
        parts[-1] += line
    return parts


def _list(title: str, lines: Iterable[str]) -> str:
    return "\n".join([title, *lines])


def _either(words: Iterable[str]) -> str:
    """Слова фільтра, кожне з нового рядка: досить будь-якого з них."""
    return "\nабо ".join(map(_quote, words))


def _live(stream: LiveStream) -> str:
    channel = f'<a href="{escape(stream.url)}">{escape(stream.name)}</a>' + _login(stream)
    return f"{channel}: {escape(stream.title)}" if stream.title else channel


def _channel(streamer: Streamer) -> str:
    return escape(streamer.name) + _login(streamer)


def _login(channel: Streamer | LiveStream) -> str:
    """Нік у дужках, якщо з імені його не видно: для /remove потрібен саме нік."""
    if channel.name.lower() == channel.login:
        return ""
    return f" ({escape(channel.login)})"


def _person(telegram_id: int) -> str:
    # Посилання відкриває профіль, якщо людина вже писала боту
    return f'<a href="tg://user?id={telegram_id}">{telegram_id}</a>'


def _quote(text: str) -> str:
    short = text if len(text) <= _MAX_QUOTE else text[:_MAX_QUOTE] + "…"
    return f"«{escape(short)}»"
