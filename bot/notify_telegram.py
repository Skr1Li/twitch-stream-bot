"""Надсилає сповіщення в Telegram-канал."""

from html import escape

from aiogram import Bot
from aiogram.exceptions import (
    ClientDecodeError,
    TelegramAPIError,
    TelegramBadRequest,
    TelegramEntityTooLarge,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
)
from aiohttp import ClientConnectorError

from bot import texts
from bot.delivery import DeliveryUnknown, NotDelivered
from bot.models import LiveStream


class TelegramNotifier:
    def __init__(self, bot: Bot, channel_id: int | str) -> None:
        self._bot = bot
        self._channel_id = channel_id

    async def send(self, stream: LiveStream, preview: bytes | None) -> None:
        text = _text(stream)
        button = InlineKeyboardButton(text=texts.WATCH, url=stream.url)
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[button]])
        try:
            if preview is not None:
                try:
                    await self._bot.send_photo(
                        self._channel_id,
                        BufferedInputFile(preview, "preview.jpg"),
                        caption=text,
                        parse_mode="HTML",
                        reply_markup=keyboard,
                    )
                    return
                except (TelegramBadRequest, TelegramEntityTooLarge):
                    # Можливо, Telegram не сподобалася картинка. Якщо справа не в ній,
                    # текст теж не пройде
                    pass
            await self._bot.send_message(
                self._channel_id,
                text,
                parse_mode="HTML",
                reply_markup=keyboard,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        except TelegramRetryAfter as error:
            raise NotDelivered("Telegram просить зачекати", error.retry_after) from error
        except TelegramNetworkError as error:
            if isinstance(error.original, ClientConnectorError):
                raise NotDelivered("немає зв'язку з Telegram") from error
            raise DeliveryUnknown("зв'язок із Telegram обірвався") from error
        except ClientDecodeError as error:
            raise DeliveryUnknown("замість Telegram відповів хтось інший") from error
        except TelegramAPIError as error:
            raise NotDelivered(f"Telegram відмовив: {error.message}") from error


def _text(stream: LiveStream) -> str:
    lines = [texts.on_air(f"<b>{escape(stream.name)}</b>")]
    if stream.title:
        lines.append(escape(stream.title))
    if stream.game:
        lines.append(f"{texts.GAME}: {escape(stream.game)}")
    return "\n".join(lines)
