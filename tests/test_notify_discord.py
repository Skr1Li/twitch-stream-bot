"""Сповіщення в Discord: вигляд, захист від пінгів і те, як розрізняються збої."""

import httpx
import pytest

from bot.delivery import DeliveryUnknown, NoConnection, NotDelivered, TargetGone
from bot.notify_discord import DiscordNotifier
from tests.factories import live
from tests.fakes import WEBHOOK_URL, client_for

PREVIEW = b"jpeg"


@pytest.fixture
async def notifier(discord):
    async with client_for(discord) as http:
        yield DiscordNotifier(http, WEBHOOK_URL)


async def test_embed_has_same_data_as_telegram(notifier, discord):
    stream = live(name="Olenka", title="Граємо на Полуниці", game="Minecraft", login="olenka_ua")
    await notifier.send(stream, PREVIEW)

    [message] = discord.messages
    assert message.embed["author"]["name"] == "🔴 Olenka в ефірі"
    assert message.embed["title"] == "Граємо на Полуниці"
    assert message.embed["fields"] == [{"name": "Гра", "value": "Minecraft"}]
    assert message.embed["description"] == "[Дивитися стрім](https://www.twitch.tv/olenka_ua)"
    assert message.embed["url"] == "https://www.twitch.tv/olenka_ua"
    assert message.embed["image"]["url"] == "attachment://preview.jpg"
    assert message.files == {"preview.jpg": PREVIEW}


async def test_without_preview_embed_has_no_picture(notifier, discord):
    await notifier.send(live(title="Граємо"), None)

    [message] = discord.messages
    assert "image" not in message.embed
    assert message.embed["title"] == "Граємо"
    assert message.files == {}


@pytest.mark.parametrize("preview", [PREVIEW, None], ids=["з прев'ю", "без прев'ю"])
async def test_title_cannot_ping_anyone(notifier, discord, preview):
    await notifier.send(live(title="@everyone @here <@123> <@&456>"), preview)

    [message] = discord.messages
    assert message.payload["allowed_mentions"] == {"parse": []}
    # Згадки спрацьовують у content, тому назві там не місце
    assert "content" not in message.payload


async def test_missing_title_and_game_are_skipped(notifier, discord):
    await notifier.send(live(name="Olenka", title="", game=""), PREVIEW)

    [message] = discord.messages
    assert message.embed["author"]["name"] == "🔴 Olenka в ефірі"
    assert "title" not in message.embed
    assert "fields" not in message.embed


async def test_too_long_title_is_cut_not_rejected(notifier, discord):
    await notifier.send(live(title="а" * 300), PREVIEW)

    assert discord.messages[0].embed["title"] == "а" * 256


async def test_thread_from_webhook_address_is_kept(discord):
    async with client_for(discord) as http:
        await DiscordNotifier(http, f"{WEBHOOK_URL}?thread_id=42").send(live(), None)

    assert dict(discord.requests[0].url.params) == {"thread_id": "42", "wait": "true"}


async def test_rate_limit_says_how_long_to_wait(notifier, discord):
    discord.broken = lambda request: httpx.Response(
        429, json={"message": "You are being rate limited.", "retry_after": 1.5, "global": False}
    )

    with pytest.raises(NotDelivered) as error:
        await notifier.send(live(), PREVIEW)
    assert error.value.retry_after == 1.5


async def test_rate_limit_without_details_is_still_not_delivered(notifier, discord):
    discord.broken = lambda request: httpx.Response(429, text="error code: 1015")

    with pytest.raises(NotDelivered) as error:
        await notifier.send(live(), PREVIEW)
    assert error.value.retry_after is None


@pytest.mark.parametrize("status", [401, 404])
async def test_deleted_webhook_is_gone(notifier, discord, status):
    discord.broken = lambda request: httpx.Response(status, json={"message": "Unknown Webhook"})

    with pytest.raises(TargetGone):
        await notifier.send(live(), PREVIEW)


def raising(error):
    def fail(request):
        raise error(f"збій {request.url}", request=request)

    return fail


@pytest.mark.parametrize(
    ("failure", "outcome"),
    [
        (lambda request: httpx.Response(400, json={"message": "Invalid Form Body"}), NotDelivered),
        (lambda request: httpx.Response(502, text="<html>Bad Gateway</html>"), NotDelivered),
        (raising(httpx.ConnectError), NoConnection),
        (raising(httpx.ConnectTimeout), NoConnection),
        (raising(httpx.ReadTimeout), DeliveryUnknown),
        (raising(httpx.RemoteProtocolError), DeliveryUnknown),
        (lambda request: httpx.Response(504, text="<html>Gateway Timeout</html>"), DeliveryUnknown),
    ],
    ids=["400", "502", "немає мережі", "не з'єднався", "не дочекався", "обрив", "504"],
)
async def test_failures_are_told_apart(notifier, discord, failure, outcome):
    discord.broken = failure

    with pytest.raises(outcome) as error:
        await notifier.send(live(), PREVIEW)
    assert type(error.value) is outcome
    assert "webhook-secret" not in str(error.value)
