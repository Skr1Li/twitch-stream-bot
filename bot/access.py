"""Визначає роль людини за її Telegram ID."""

from collections.abc import Collection
from enum import IntEnum

from bot.db import Database


class Role(IntEnum):
    """Ролі за зростанням прав: старша може все, що й молодша."""

    GUEST = 0
    MODERATOR = 1
    ADMIN = 2


class Access:
    def __init__(self, db: Database, admin_ids: Collection[int]) -> None:
        self._db = db
        self._admin_ids = admin_ids

    async def role_of(self, telegram_id: int) -> Role:
        if telegram_id in self._admin_ids:
            return Role.ADMIN
        if await self._db.is_moderator(telegram_id):
            return Role.MODERATOR
        return Role.GUEST
