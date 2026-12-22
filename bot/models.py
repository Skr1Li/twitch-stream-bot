"""Типи, якими обмінюються модулі бота."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Target(StrEnum):
    """Куди йдуть сповіщення."""

    TELEGRAM = "telegram"
    DISCORD = "discord"


class Setting(StrEnum):
    """Що адмін вмикає й вимикає в /settings. Значення збігаються з полями Settings."""

    TELEGRAM = "telegram"
    DISCORD = "discord"
    WORD_FILTER = "word_filter"


@dataclass(frozen=True, slots=True)
class Settings:
    telegram: bool = True
    discord: bool = True
    word_filter: bool = True
    filter_words: tuple[str, ...] = ()

    @property
    def active_words(self) -> tuple[str, ...]:
        """Слова, за якими зараз відбираються стріми для Discord. Порожньо, якщо йдуть усі."""
        return self.filter_words if self.word_filter else ()


@dataclass(frozen=True, slots=True)
class Streamer:
    user_id: str
    login: str
    name: str


@dataclass(frozen=True, slots=True)
class LiveStream:
    """Стрім, який зараз в ефірі, за відповіддю Twitch."""

    stream_id: str
    user_id: str
    login: str
    name: str
    title: str
    game: str
    started_at: datetime
    thumbnail_url: str

    @property
    def url(self) -> str:
        return f"https://www.twitch.tv/{self.login}"


@dataclass(frozen=True, slots=True)
class Broadcast:
    """Стрім, яким його пам'ятає бот.

    Якщо стрім обірвався й відновився, це той самий запис із новим stream_id.
    """

    id: int
    user_id: str
    stream_id: str
    title: str
    game: str
    started_at: datetime
    last_seen_at: datetime
    offline_since: datetime | None
