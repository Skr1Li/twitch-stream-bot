"""Те, що спільне для всіх команд, і /start."""

from aiogram.types import InlineKeyboardMarkup, LinkPreviewOptions, Message

from bot import texts
from bot.access import Role


async def reply(message: Message, text: str, keyboard: InlineKeyboardMarkup | None = None) -> None:
    """Відповідає на команду. Задовгий текст ділить на кілька повідомлень."""
    for part in texts.split(text):
        await message.answer(
            part,
            parse_mode="HTML",
            reply_markup=keyboard,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )


async def start(message: Message, role: Role) -> None:
    await reply(message, texts.start(message.from_user.id, role))
