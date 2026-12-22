"""Готові дані для тестів."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from bot.models import LiveStream, Streamer

NOW = datetime(2026, 1, 10, 18, 0, tzinfo=UTC)

OLENKA = Streamer(user_id="101", login="olenka_ua", name="Olenka")
TARAS = Streamer(user_id="102", login="taras", name="Taras")

_OLENKA_LIVE = LiveStream(
    stream_id="s-1",
    user_id="101",
    login="olenka_ua",
    name="Olenka",
    title="Вечірній стрім",
    game="Minecraft",
    started_at=NOW - timedelta(minutes=1),
    thumbnail_url="https://static-cdn.jtvnw.net/previews-ttv/live_user_olenka_ua-{width}x{height}.jpg",
)


def live(streamer: Streamer = OLENKA, **changes) -> LiveStream:
    """Стрім стрімера в ефірі; changes замінює окремі поля."""
    return replace(
        _OLENKA_LIVE,
        **{
            "user_id": streamer.user_id,
            "login": streamer.login,
            "name": streamer.name,
            "stream_id": f"s-{streamer.login}",
            **changes,
        },
    )


def minutes(count: float) -> timedelta:
    return timedelta(minutes=count)
