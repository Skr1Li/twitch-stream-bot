"""Перевіряє роль перед кожною командою й кожним натисканням кнопки."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.dispatcher.flags import get_flag
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.access import Access, Role


class RoleGuard(BaseMiddleware):
    def __init__(self, access: Access) -> None:
        self._access = access

    async def __call__(
        self,
        handler: Callable[[Message | CallbackQuery, dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: dict[str, Any],
    ) -> Any:  # noqa: ANN401
        # Якщо для команди забули вказати роль, вона доступна лише адміну
        needed = get_flag(data, "role", default=Role.ADMIN)
        role = await self._access.role_of(event.from_user.id)
        if role < needed:
            text = texts.refusal(needed)
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            else:
                await event.answer(text)
            return None
        return await handler(event, {**data, "role": role})
