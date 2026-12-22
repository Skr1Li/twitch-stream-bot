"""База SQLite: стрімери, стріми, надіслані сповіщення, модератори й налаштування.

Кожна зміна це один SQL-запит з автоматичною фіксацією: він або виконався цілком, або ні.
Тому цикл перевірки й команди безпечно користуються одним з'єднанням.
"""

import json
import sqlite3
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite

from bot.models import Broadcast, LiveStream, Setting, Settings, Streamer, Target

_SCHEMA = """
CREATE TABLE IF NOT EXISTS streamers (
    user_id TEXT PRIMARY KEY,
    login TEXT NOT NULL,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS broadcasts (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL,
    stream_id TEXT NOT NULL,
    title TEXT NOT NULL,
    game TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    last_seen_at INTEGER NOT NULL,
    offline_since INTEGER
);
CREATE INDEX IF NOT EXISTS broadcasts_by_user ON broadcasts (user_id, id);

CREATE TABLE IF NOT EXISTS notifications (
    broadcast_id INTEGER NOT NULL REFERENCES broadcasts (id),
    target TEXT NOT NULL,
    PRIMARY KEY (broadcast_id, target)
);

CREATE TABLE IF NOT EXISTS moderators (telegram_id INTEGER PRIMARY KEY);

CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, enabled INTEGER NOT NULL);

-- Рядок завжди один: слова змінюються всі разом
CREATE TABLE IF NOT EXISTS filter_words (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    words TEXT NOT NULL
);
"""


class DatabaseUnavailable(Exception):
    """Файл бази не вдалося відкрити."""


@asynccontextmanager
async def open_database(path: Path) -> AsyncIterator["Database"]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = await aiosqlite.connect(path, isolation_level=None)
    except (OSError, sqlite3.Error) as error:
        raise DatabaseUnavailable(f"{path}: {error}") from error
    try:
        connection.row_factory = aiosqlite.Row
        try:
            await connection.executescript(_SCHEMA)
        except sqlite3.Error as error:
            raise DatabaseUnavailable(f"{path}: {error}") from error
        yield Database(connection)
    finally:
        await connection.close()


class Database:
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._connection = connection

    # Стрімери

    async def add_streamer(self, streamer: Streamer) -> bool:
        """Додає стрімера. False, якщо він уже є."""
        return await self._change(
            "INSERT INTO streamers (user_id, login, name) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            streamer.user_id,
            streamer.login,
            streamer.name,
        )

    async def remove_streamer(self, login: str) -> list[Streamer]:
        """Прибирає стрімера й повертає його. Порожній список, якщо такого не було.

        Зрідка їх двоє: один змінив нік, поки не був в ефірі, а його старий нік зайняв інший.
        Стріми й надіслані сповіщення лишаються, щоб після повторного додавання не було дубля.
        """
        rows = await self._rows(
            "DELETE FROM streamers WHERE login = ? RETURNING user_id, login, name", login
        )
        return [Streamer(**row) for row in rows]

    async def rename_streamer(self, user_id: str, *, login: str, name: str) -> None:
        await self._change(
            "UPDATE streamers SET login = ?, name = ? WHERE user_id = ?", login, name, user_id
        )

    async def list_streamers(self) -> list[Streamer]:
        rows = await self._rows("SELECT user_id, login, name FROM streamers ORDER BY login")
        return [Streamer(**row) for row in rows]

    # Стріми

    async def add_broadcast(self, stream: LiveStream, now: datetime) -> int:
        """Запам'ятовує новий стрім і повертає номер запису."""
        async with self._connection.execute(
            "INSERT INTO broadcasts (user_id, stream_id, title, game, started_at, last_seen_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                stream.user_id,
                stream.stream_id,
                stream.title,
                stream.game,
                _to_unix(stream.started_at),
                _to_unix(now),
            ),
        ) as cursor:
            return cursor.lastrowid

    async def update_broadcast(self, broadcast_id: int, stream: LiveStream, now: datetime) -> None:
        """Стрім знову видно в ефірі: оновлює його дані й скидає позначку про кінець."""
        await self._change(
            "UPDATE broadcasts SET stream_id = ?, title = ?, game = ?, started_at = ?,"
            " last_seen_at = ?, offline_since = NULL WHERE id = ?",
            stream.stream_id,
            stream.title,
            stream.game,
            _to_unix(stream.started_at),
            _to_unix(now),
            broadcast_id,
        )

    async def mark_offline(self, broadcast_id: int, now: datetime) -> None:
        """Стріму вже не видно. Запам'ятовується лише перший такий момент."""
        await self._change(
            "UPDATE broadcasts SET offline_since = ? WHERE id = ? AND offline_since IS NULL",
            _to_unix(now),
            broadcast_id,
        )

    async def latest_broadcasts(self) -> dict[str, Broadcast]:
        """Останній відомий стрім кожного каналу за ID каналу."""
        rows = await self._rows(
            "SELECT * FROM broadcasts WHERE id IN (SELECT MAX(id) FROM broadcasts GROUP BY user_id)"
        )
        return {row["user_id"]: _broadcast(row) for row in rows}

    # Надіслані сповіщення

    async def claim_notification(self, broadcast_id: int, target: Target) -> bool:
        """Записує, що сповіщення надсилається. False, якщо його вже надсилали."""
        return await self._change(
            "INSERT INTO notifications (broadcast_id, target) VALUES (?, ?) ON CONFLICT DO NOTHING",
            broadcast_id,
            target,
        )

    async def release_notification(self, broadcast_id: int, target: Target) -> None:
        """Сповіщення точно не дійшло: його можна надіслати ще раз."""
        await self._change(
            "DELETE FROM notifications WHERE broadcast_id = ? AND target = ?", broadcast_id, target
        )

    async def notified_targets(self, broadcast_id: int) -> set[Target]:
        rows = await self._rows(
            "SELECT target FROM notifications WHERE broadcast_id = ?", broadcast_id
        )
        return {Target(row["target"]) for row in rows}

    # Модератори

    async def add_moderator(self, telegram_id: int) -> bool:
        """Додає модератора. False, якщо він уже є."""
        return await self._change(
            "INSERT INTO moderators (telegram_id) VALUES (?) ON CONFLICT DO NOTHING", telegram_id
        )

    async def remove_moderator(self, telegram_id: int) -> bool:
        """Прибирає модератора. False, якщо такого не було."""
        return await self._change("DELETE FROM moderators WHERE telegram_id = ?", telegram_id)

    async def is_moderator(self, telegram_id: int) -> bool:
        return bool(await self._rows("SELECT 1 FROM moderators WHERE telegram_id = ?", telegram_id))

    async def list_moderators(self) -> list[int]:
        rows = await self._rows("SELECT telegram_id FROM moderators ORDER BY telegram_id")
        return [row["telegram_id"] for row in rows]

    # Налаштування

    async def get_settings(self) -> Settings:
        """Налаштування. Чого немає в базі, те має значення за замовчуванням."""
        rows = await self._rows("SELECT name, enabled FROM settings")
        # Старіша версія бота могла лишити налаштування, якого вже немає
        switches = {row["name"]: bool(row["enabled"]) for row in rows if row["name"] in Setting}
        words = await self._rows("SELECT words FROM filter_words")
        return Settings(
            **switches, filter_words=tuple(json.loads(words[0]["words"])) if words else ()
        )

    async def set_setting(self, setting: Setting, enabled: bool) -> None:
        await self._change(
            "INSERT INTO settings (name, enabled) VALUES (?, ?)"
            " ON CONFLICT (name) DO UPDATE SET enabled = excluded.enabled",
            setting,
            enabled,
        )

    async def set_filter_words(self, words: Sequence[str]) -> None:
        await self._change(
            "INSERT INTO filter_words (id, words) VALUES (1, ?)"
            " ON CONFLICT (id) DO UPDATE SET words = excluded.words",
            json.dumps(words, ensure_ascii=False),
        )

    async def _change(self, sql: str, *params: object) -> bool:
        """Виконує запит і каже, чи змінився хоч один рядок."""
        async with self._connection.execute(sql, params) as cursor:
            return cursor.rowcount > 0

    async def _rows(self, sql: str, *params: object) -> list[aiosqlite.Row]:
        async with self._connection.execute(sql, params) as cursor:
            return list(await cursor.fetchall())


def _broadcast(row: aiosqlite.Row) -> Broadcast:
    return Broadcast(
        id=row["id"],
        user_id=row["user_id"],
        stream_id=row["stream_id"],
        title=row["title"],
        game=row["game"],
        started_at=_from_unix(row["started_at"]),
        last_seen_at=_from_unix(row["last_seen_at"]),
        offline_since=None if row["offline_since"] is None else _from_unix(row["offline_since"]),
    )


def _to_unix(moment: datetime) -> int:
    return int(moment.timestamp())


def _from_unix(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)
