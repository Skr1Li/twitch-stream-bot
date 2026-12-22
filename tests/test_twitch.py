"""Клієнт Twitch: токен, запити по 100 каналів, збої, не схожі на «ніхто не в ефірі»."""

import json

import httpx
import pytest

from bot.models import Streamer
from bot.twitch import TwitchAccessDenied, TwitchClient, TwitchError, parse_login
from tests.factories import OLENKA, TARAS, live
from tests.fakes import _stream_json, client_for


@pytest.fixture
def clock():
    """Годинник, який тест переводить сам: clock.now += секунди."""

    class Clock:
        now = 1000.0

        def __call__(self) -> float:
            return self.now

    return Clock()


@pytest.fixture
async def client(twitch, clock):
    async with client_for(twitch) as http:
        yield TwitchClient(http, "client-id", "client-secret", clock=clock)


# Стріми


async def test_live_streams_are_returned_by_channel(twitch, client):
    twitch.live = [live(OLENKA, title="На Полуниці", game="Minecraft")]

    assert await client.get_streams(["101", "102"]) == {
        "101": live(OLENKA, title="На Полуниці", game="Minecraft")
    }


async def test_more_than_hundred_channels_are_split(twitch, client):
    channels = [Streamer(str(n), f"user{n}", f"User{n}") for n in range(250)]
    twitch.live = [live(channel) for channel in channels]

    streams = await client.get_streams([channel.user_id for channel in channels])

    assert set(streams) == {str(n) for n in range(250)}
    sizes = [len(r.url.params.get_list("user_id")) for r in twitch.asked("/helix/streams")]
    assert sizes == [100, 100, 50]


async def test_failure_of_one_part_fails_whole_request(twitch, client):
    def second_part_fails(request):
        if len(twitch.asked("/helix/streams")) == 2:
            return httpx.Response(503)
        return None

    twitch.broken = second_part_fails

    with pytest.raises(TwitchError):
        await client.get_streams([str(n) for n in range(101)])


async def test_empty_list_does_not_ask_twitch(twitch, client):
    twitch.live = [live(OLENKA)]

    assert await client.get_streams([]) == {}
    assert twitch.requests == []


# Токен


async def test_token_is_reused(twitch, client):
    await client.get_streams(["101"])
    await client.get_streams(["101"])

    assert twitch.tokens_issued == 1


async def test_expired_token_is_replaced(twitch, client, clock):
    twitch.expires_in = 3600
    await client.get_streams(["101"])

    clock.now += 3590  # до кінця строку лишилося 10 секунд
    twitch.revoke_token()
    twitch.live = [live(OLENKA)]

    assert "101" in await client.get_streams(["101"])
    assert twitch.tokens_issued == 2
    # Бот замінив токен завчасно, а не після відмови
    assert len(twitch.asked("/helix/streams")) == 2


async def test_token_revoked_early_is_replaced(twitch, client):
    twitch.live = [live(OLENKA)]
    await client.get_streams(["101"])

    twitch.revoke_token()

    assert "101" in await client.get_streams(["101"])
    assert twitch.tokens_issued == 2


async def test_wrong_secret_is_explained(twitch):
    async with client_for(twitch) as http:
        client = TwitchClient(http, "client-id", "не той секрет")
        with pytest.raises(TwitchAccessDenied, match="TWITCH_CLIENT_SECRET"):
            await client.renew_token()


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_token_server_failure_is_not_blamed_on_secret(twitch, client, status):
    twitch.broken = lambda request: httpx.Response(status)

    with pytest.raises(TwitchError) as error:
        await client.renew_token()
    assert not isinstance(error.value, TwitchAccessDenied)


async def test_secret_is_not_in_address(twitch, client):
    await client.get_streams(["101"])

    assert not any("client-secret" in str(request.url) for request in twitch.requests)


# Збої


def raising(error):
    def fail(request):
        raise error("збій", request=request)

    return fail


@pytest.mark.parametrize(
    "failure",
    [
        raising(httpx.ConnectTimeout),
        raising(httpx.ReadTimeout),
        raising(httpx.ConnectError),
        lambda request: httpx.Response(500, json={"data": []}),
        lambda request: httpx.Response(503, text="<html>Service Unavailable</html>"),
        lambda request: httpx.Response(429, json={"status": 429, "message": "Too Many Requests"}),
        lambda request: httpx.Response(401, json={"status": 401, "message": "Unauthorized"}),
        lambda request: httpx.Response(200, text="<html>technical works</html>"),
        lambda request: httpx.Response(200, json={"message": "ok"}),
        lambda request: httpx.Response(200, json={"data": [{"id": "1", "type": "live"}]}),
        lambda request: httpx.Response(200, json=[]),
    ],
    ids=[
        "не з'єднався",
        "не дочекався",
        "немає мережі",
        "500",
        "503",
        "429",
        "401 щоразу",
        "сторінка замість JSON",
        "немає data",
        "бракує полів",
        "не той JSON",
    ],
)
async def test_failure_is_not_taken_for_empty_answer(twitch, client, failure):
    await client.get_streams(["101"])  # токен уже є, ламається лише запит стрімів
    twitch.broken = lambda request: None if request.url.host == "id.twitch.tv" else failure(request)

    with pytest.raises(TwitchError):
        await client.get_streams(["101"])


@pytest.fixture
def answer_with(twitch, client):
    """Twitch відповідає двома стрімами, у першого з яких змінено поля."""

    async def ask(**fields):
        await client.get_streams(["101"])  # токен уже є
        data = [{**_stream_json(live(OLENKA)), **fields}, _stream_json(live(TARAS))]
        body = json.dumps({"data": data}).encode()
        twitch.broken = lambda request: httpx.Response(200, content=body)
        return await client.get_streams(["101", "102"])

    return ask


@pytest.mark.parametrize("fields", [{"started_at": ""}, {"started_at": None}, {"id": None}])
async def test_broken_stream_does_not_hide_the_others(answer_with, caplog, fields):
    assert await answer_with(**fields) == {"102": live(TARAS)}
    assert "незрозумілий стрім" in caplog.text


async def test_broken_stream_alone_in_its_hundred_does_not_hide_the_others(twitch, client):
    await client.get_streams(["102"])  # токен уже є

    def answer(request):
        is_first = "102" in request.url.params.get_list("user_id")
        stream = _stream_json(live(TARAS)) if is_first else {"id": "1", "type": ""}
        return httpx.Response(200, json={"data": [stream]})

    twitch.broken = answer
    channels = ["102", *(str(number) for number in range(1000, 1100))]

    assert await client.get_streams(channels) == {"102": live(TARAS)}


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"title": None}, {"title": ""}),
        ({"game_name": None}, {"game": ""}),
        ({"thumbnail_url": None}, {"thumbnail_url": ""}),
        # Половина емодзі: таку назву не записати в базу
        ({"title": "Стрім \ud83d"}, {"title": "Стрім ?"}),
    ],
)
async def test_odd_text_is_repaired(answer_with, fields, expected):
    assert await answer_with(**fields) == {"101": live(OLENKA, **expected), "102": live(TARAS)}


async def test_unreachable_token_server_is_a_failure(twitch, client):
    twitch.broken = raising(httpx.ConnectTimeout)

    with pytest.raises(TwitchError):
        await client.get_streams(["101"])


# Пошук каналу


async def test_channel_is_found_by_login(twitch, client):
    twitch.streamers = [OLENKA, TARAS]

    assert await client.get_user("olenka_ua") == OLENKA


async def test_missing_channel_is_none(twitch, client):
    twitch.streamers = [TARAS]

    assert await client.get_user("olenka_ua") is None


async def test_failure_is_not_taken_for_missing_channel(twitch, client):
    twitch.broken = lambda request: httpx.Response(503)

    with pytest.raises(TwitchError):
        await client.get_user("olenka_ua")


@pytest.mark.parametrize(
    ("text", "login"),
    [
        ("olenka_ua", "olenka_ua"),
        ("Olenka_UA", "olenka_ua"),
        ("@olenka_ua", "olenka_ua"),
        ("  olenka_ua  ", "olenka_ua"),
        ("xqc", "xqc"),
        ("twitch.tv/olenka_ua", "olenka_ua"),
        ("https://www.twitch.tv/Olenka_UA", "olenka_ua"),
        ("http://twitch.tv/olenka_ua/", "olenka_ua"),
        ("https://m.twitch.tv/olenka_ua?desktop-redirect=true", "olenka_ua"),
        ("https://www.twitch.tv/olenka_ua/videos", "olenka_ua"),
        ("", None),
        ("два слова", None),
        ("olenka taras", None),
        ("a" * 26, None),
        ("https://www.youtube.com/olenka_ua", None),
        ("https://twitch.tv.example.com/olenka_ua", None),
        ("https://www.twitch.tv/", None),
        ("https://www.twitch.tv/videos/123456", None),
        ("https://www.twitch.tv/directory/all", None),
        ("https://www.twitch.tv/popout/olenka_ua/chat", None),
        ("https://www.twitch.tv/moderator/olenka_ua", None),
    ],
)
def test_login_is_read_from_nick_or_link(text, login):
    assert parse_login(text) == login
