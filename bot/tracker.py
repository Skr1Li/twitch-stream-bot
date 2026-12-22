"""Вирішує, який стрім новий, а який той самий, і куди про нього сповістити.

До мережі не звертається: відповідь Twitch отримує готовою.
"""

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta

from bot.db import Database
from bot.models import Broadcast, LiveStream, Settings, Streamer, Target
from bot.title_filter import mentions_any

# Стрім, який відновився не пізніше ніж за цей час, вважається тим самим
_RESUME_WINDOW = timedelta(minutes=10)


async def track_streams(
    db: Database, streamers: Iterable[Streamer], live: Mapping[str, LiveStream], now: datetime
) -> list[tuple[int, LiveStream]]:
    """Запам'ятовує результат вдалої перевірки.

    Повертає стріми в ефірі. Номер запису перед стрімом не змінюється, поки стрім той самий.
    """
    known = await db.latest_broadcasts()
    on_air = []
    for streamer in streamers:
        stream = live.get(streamer.user_id)
        broadcast = known.get(streamer.user_id)
        if stream is None:
            if broadcast is not None and broadcast.offline_since is None:
                await db.mark_offline(broadcast.id, now)
            continue

        if (stream.login, stream.name) != (streamer.login, streamer.name):
            await db.rename_streamer(streamer.user_id, login=stream.login, name=stream.name)

        if broadcast is not None and _is_same(broadcast, stream):
            broadcast_id = broadcast.id
            await db.update_broadcast(broadcast_id, stream, now)
        else:
            broadcast_id = await db.add_broadcast(stream, now)
        on_air.append((broadcast_id, stream))
    return on_air


def wanted_targets(title: str, settings: Settings) -> list[Target]:
    """Куди має піти сповіщення про стрім з такою назвою за нинішніх налаштувань."""
    targets = []
    if settings.telegram:
        targets.append(Target.TELEGRAM)
    words = settings.active_words
    if settings.discord and (not words or mentions_any(title, words)):
        targets.append(Target.DISCORD)
    return targets


def _is_same(broadcast: Broadcast, stream: LiveStream) -> bool:
    if stream.stream_id == broadcast.stream_id:
        return True
    # Якщо кінця ніхто не бачив (бот був вимкнений), рахуємо від останнього разу в ефірі
    ended_at = broadcast.offline_since or broadcast.last_seen_at
    return stream.started_at - ended_at <= _RESUME_WINDOW
