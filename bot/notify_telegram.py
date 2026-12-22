"""Надсилає сповіщення в Telegram-канал."""

from html import escape
from typing import Any

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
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
from aiohttp import ClientConnectorError, ClientTimeout, ConnectionTimeoutError, TCPConnector

from bot import texts
from bot.delivery import DeliveryUnknown, NoConnection, NotDelivered
from bot.models import LiveStream

# Скільки секунд чекати з'єднання з Telegram
_CONNECT_TIMEOUT = 15


class _Connector(TCPConnector):
    """Окремо обмежує час на з'єднання.

    aiogram обмежує лише весь запит. Тоді не видно, чи запит не почався і його можна
    повторити, чи загубилася відповідь.
    """

    async def connect(self, req: Any, traces: Any, timeout: ClientTimeout) -> Any:  # noqa: ANN401, ASYNC109
        limits = ClientTimeout(total=timeout.total, connect=_CONNECT_TIMEOUT)
        return await super().connect(req, traces, limits)


def create_session() -> AiohttpSession:
    """З'єднання для Telegram-бота."""
    session = AiohttpSession()
    session._connector_type = _Connector
    return session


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
            if isinstance(error.original, ClientConnectorError | ConnectionTimeoutError):
                raise NoConnection("немає зв'язку з Telegram") from error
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
