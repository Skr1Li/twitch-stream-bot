"""Сповіщення в Telegram: вигляд, екранування й те, як розрізняються збої."""

import asyncio

import pytest
from aiogram import Bot
from aiogram.exceptions import (
    ClientDecodeError,
    TelegramBadRequest,
    TelegramEntityTooLarge,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.methods import SendMessage, SendPhoto
from aiohttp import (
    ClientConnectionError,
    ClientConnectorError,
    ConnectionTimeoutError,
    TCPConnector,
)
from aiohttp.client_reqrep import ConnectionKey

from bot.delivery import DeliveryUnknown, NoConnection, NotDelivered
from bot.notify_telegram import TelegramNotifier, create_session
from tests.conftest import CHANNEL_ID
from tests.factories import live

PREVIEW = b"jpeg"


@pytest.fixture
def notifier(telegram):
    return TelegramNotifier(telegram.bot, CHANNEL_ID)


def button(message):
    [[only]] = message.reply_markup.inline_keyboard
    return only.text, only.url


async def test_post_has_preview_text_and_button(notifier, telegram, channel):
    stream = live(name="Olenka", title="Граємо на Полуниці", game="Minecraft", login="olenka_ua")
    await notifier.send(stream, PREVIEW)

    [post] = channel.messages
    assert post.photo
    assert telegram.calls.last(SendPhoto).photo.data == PREVIEW
    assert post.caption == "🔴 Olenka в ефірі\nГраємо на Полуниці\nГра: Minecraft"
    assert button(post) == ("Дивитися стрім", "https://www.twitch.tv/olenka_ua")


async def test_without_preview_post_is_text(notifier, telegram, channel):
    await notifier.send(live(name="Olenka", title="Граємо", game="Minecraft"), None)

    [post] = channel.messages
    assert not post.photo
    assert post.text == "🔴 Olenka в ефірі\nГраємо\nГра: Minecraft"
    assert button(post) == ("Дивитися стрім", "https://www.twitch.tv/olenka_ua")


async def test_link_in_title_does_not_open_preview(notifier, telegram):
    await notifier.send(live(title="Чат: discord.gg/abc"), None)

    assert telegram.calls.last(SendMessage).link_preview_options.is_disabled


@pytest.mark.parametrize("preview", [PREVIEW, None], ids=["фото", "текст"])
async def test_special_characters_are_shown_as_is(notifier, channel, preview):
    stream = live(name="A<b", title="<b>Полуниця</b> & <3 &amp;", game="Tom & Jerry <2>")
    await notifier.send(stream, preview)

    [post] = channel.messages
    assert (post.caption or post.text) == (
        "🔴 A<b в ефірі\n<b>Полуниця</b> & <3 &amp;\nГра: Tom & Jerry <2>"
    )


@pytest.mark.parametrize(
    ("title", "game", "text"),
    [
        ("", "Minecraft", "🔴 Olenka в ефірі\nГра: Minecraft"),
        ("Граємо", "", "🔴 Olenka в ефірі\nГраємо"),
        ("", "", "🔴 Olenka в ефірі"),
    ],
)
async def test_missing_line_is_skipped(notifier, channel, title, game, text):
    await notifier.send(live(name="Olenka", title=title, game=game), PREVIEW)

    assert channel.messages[-1].caption == text


@pytest.mark.parametrize("error", [TelegramBadRequest, TelegramEntityTooLarge])
async def test_rejected_picture_is_replaced_by_text(notifier, telegram, channel, error):
    telegram.on(SendPhoto).raises(error)

    await notifier.send(live(title="Граємо"), PREVIEW)

    [post] = channel.messages
    assert "Граємо" in post.text


async def test_flood_limit_says_how_long_to_wait(notifier, telegram):
    method = SendPhoto(chat_id=CHANNEL_ID, photo="x")
    telegram.on(SendPhoto).raises(TelegramRetryAfter(method, "Too Many Requests", retry_after=37))

    with pytest.raises(NotDelivered) as error:
        await notifier.send(live(), PREVIEW)
    assert error.value.retry_after == 37


@pytest.mark.parametrize("error", [TelegramForbiddenError, TelegramServerError])
async def test_refusal_means_not_delivered(notifier, telegram, error):
    telegram.on(SendPhoto).raises(error)

    with pytest.raises(NotDelivered):
        await notifier.send(live(), PREVIEW)


async def test_bot_without_rights_in_channel_is_not_delivered(telegram):
    foreign = telegram.add_channel("Чужий", bot_status="member")

    with pytest.raises(NotDelivered, match="administrator rights"):
        await TelegramNotifier(telegram.bot, foreign.id).send(live(), PREVIEW)


def network_error(original):
    error = TelegramNetworkError(SendPhoto(chat_id=CHANNEL_ID, photo="x"), "збій")
    error.original = original
    return error


KEY = ConnectionKey("api.telegram.org", 443, True, True, None, None, None)


@pytest.mark.parametrize(
    "original",
    [ClientConnectorError(KEY, OSError("немає мережі")), ConnectionTimeoutError("не з'єднався")],
)
async def test_no_connection_means_not_delivered(notifier, telegram, original):
    telegram.on(SendPhoto).raises(network_error(original))

    with pytest.raises(NoConnection):
        await notifier.send(live(), PREVIEW)


async def test_connection_that_hangs_is_given_up_early(monkeypatch):
    """Мережа мовчки губить пакети: надсилання не почалося, тож його можна повторити."""

    async def hang(self, *args, **kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(TCPConnector, "_create_connection", hang)
    monkeypatch.setattr("bot.notify_telegram._CONNECT_TIMEOUT", 0.01)

    async with Bot("1:token", session=create_session()) as bot:
        with pytest.raises(NoConnection):
            async with asyncio.timeout(5):
                await TelegramNotifier(bot, CHANNEL_ID).send(live(), PREVIEW)


async def test_unreadable_answer_means_unknown(notifier, telegram):
    """Замість Telegram відповів проксі: чи дійшов запит до Telegram, невідомо."""

    async def proxy_page(make_request, bot, method):
        raise ClientDecodeError("Failed to decode object", ValueError(), "<html>502</html>")

    telegram.bot.session.middleware(proxy_page)

    with pytest.raises(DeliveryUnknown):
        await notifier.send(live(), PREVIEW)


@pytest.mark.parametrize("original", [TimeoutError(), ClientConnectionError("обрив")])
async def test_broken_connection_means_unknown(notifier, telegram, original):
    telegram.on(SendPhoto).raises(network_error(original))

    with pytest.raises(DeliveryUnknown):
        await notifier.send(live(), PREVIEW)
