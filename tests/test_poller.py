"""Цикл перевірки цілком: Twitch, база, Telegram і Discord разом, підставні лише сервери."""

import asyncio
from datetime import timedelta

import httpx
import pytest
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.methods import SendMessage, SendPhoto

from bot.db import open_database
from bot.models import Setting, Streamer, Target
from bot.notify_discord import DiscordBotNotifier, DiscordWebhookNotifier
from bot.notify_telegram import TelegramNotifier
from bot.poller import Poller
from bot.twitch import TwitchClient
from tests.conftest import CHANNEL_ID
from tests.factories import NOW, OLENKA, TARAS, live, minutes
from tests.fakes import DISCORD_BOT_TOKEN, DISCORD_CHANNEL_ID, WEBHOOK_URL, client_for

WORDS = ("полуниця",)
WITH = "Граємо на Полуниці"
WITHOUT = "Просто граємо"


@pytest.fixture
async def http(twitch, discord):
    async with client_for(twitch, discord) as client:
        yield client


@pytest.fixture
def make_poller(telegram, http):
    """Створює цикл перевірки. Другий виклик з тією самою базою це перезапуск бота."""

    def make(db, **notifiers):
        return Poller(
            db,
            TwitchClient(http, "client-id", "client-secret"),
            http,
            {
                Target.TELEGRAM: TelegramNotifier(telegram.bot, CHANNEL_ID),
                Target.DISCORD: DiscordWebhookNotifier(http, WEBHOOK_URL),
                **notifiers,
            },
        )

    return make


@pytest.fixture
async def poller(db, make_poller):
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)
    return make_poller(db)


@pytest.fixture
async def poller_with_discord_bot(db, make_poller, http):
    """Те саме, але в Discord пише бот, а не вебхук."""
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)
    return make_poller(db, discord=DiscordBotNotifier(http, DISCORD_BOT_TOKEN, DISCORD_CHANNEL_ID))


@pytest.fixture(params=["poller", "poller_with_discord_bot"])
def any_poller(request):
    return request.getfixturevalue(request.param)


@pytest.fixture
def in_telegram(channel):
    """Імена стрімерів, про яких написано в канал, за порядком."""

    def names():
        texts = [post.caption or post.text for post in channel.messages]
        return [text.removeprefix("🔴 ").split(" в ефірі")[0] for text in texts]

    return names


@pytest.fixture
def in_discord(discord):
    def names():
        authors = [message.embed["author"]["name"] for message in discord.messages]
        return [author.removeprefix("🔴 ").split(" в ефірі")[0] for author in authors]

    return names


# Кожен стрім один раз


async def test_stream_is_announced_once_everywhere(twitch, poller, in_telegram, in_discord):
    twitch.live = [live(OLENKA, title=WITH)]

    for minute in range(3):
        await poller.check(NOW + minutes(minute))

    assert in_telegram() == ["Olenka"]
    assert in_discord() == ["Olenka"]


async def test_restart_does_not_repeat_announcements(
    twitch, db_path, make_poller, in_telegram, in_discord
):
    twitch.live = [live(OLENKA, title=WITH)]
    async with open_database(db_path) as db:
        await db.add_streamer(OLENKA)
        await make_poller(db).check(NOW)

    async with open_database(db_path) as db:
        await make_poller(db).check(NOW + minutes(1))

    assert in_telegram() == ["Olenka"]
    assert in_discord() == ["Olenka"]


async def test_resumed_stream_is_not_announced_again(twitch, poller, in_telegram, in_discord):
    twitch.live = [live(OLENKA, title=WITH, stream_id="s-1")]
    await poller.check(NOW)
    twitch.live = []
    await poller.check(NOW + minutes(1))
    twitch.live = [live(OLENKA, title=WITH, stream_id="s-2", started_at=NOW + minutes(8))]
    await poller.check(NOW + minutes(9))

    assert in_telegram() == ["Olenka"]
    assert in_discord() == ["Olenka"]


async def test_next_stream_is_announced(twitch, poller, in_telegram, in_discord):
    twitch.live = [live(OLENKA, title=WITH, stream_id="s-1")]
    await poller.check(NOW)
    twitch.live = []
    await poller.check(NOW + minutes(1))
    twitch.live = [live(OLENKA, title=WITH, stream_id="s-2", started_at=NOW + minutes(60))]
    await poller.check(NOW + minutes(61))

    assert in_telegram() == ["Olenka", "Olenka"]
    assert in_discord() == ["Olenka", "Olenka"]


async def test_streamer_added_again_is_not_announced_again(twitch, db, poller, in_telegram):
    twitch.live = [live(OLENKA)]
    await poller.check(NOW)
    await db.remove_streamer("olenka_ua")
    await poller.check(NOW + minutes(1))
    await db.add_streamer(OLENKA)
    await poller.check(NOW + minutes(2))

    assert in_telegram() == ["Olenka"]


async def test_stream_that_was_already_running_is_announced(
    twitch, db, make_poller, in_telegram, in_discord
):
    """Стрімера додали, коли він уже п'ять годин в ефірі."""
    twitch.live = [live(OLENKA, title=WITH, started_at=NOW - minutes(300))]
    poller = make_poller(db)
    await poller.check(NOW)
    assert in_telegram() == []

    await db.add_streamer(OLENKA)
    await poller.check(NOW + minutes(1))
    assert (in_telegram(), in_discord()) == (["Olenka"], ["Olenka"])


# Слово фільтра й налаштування


async def test_without_filter_every_stream_goes_to_discord(twitch, poller, in_discord):
    twitch.live = [live(OLENKA, title=WITHOUT)]
    await poller.check(NOW)

    assert in_discord() == ["Olenka"]


async def test_discord_gets_only_titles_with_word(twitch, db, poller, in_telegram, in_discord):
    await db.set_filter_words(WORDS)
    twitch.live = [live(OLENKA, title=WITHOUT), live(TARAS, title=WITH)]

    await poller.check(NOW)

    assert in_telegram() == ["Olenka", "Taras"]
    assert in_discord() == ["Taras"]


async def test_word_in_the_middle_of_stream(twitch, db, poller, in_telegram, in_discord):
    await db.set_filter_words(WORDS)
    for minute, title in enumerate([WITHOUT, WITH, WITH, WITHOUT, WITH]):
        twitch.live = [live(OLENKA, title=title)]
        await poller.check(NOW + minutes(minute))
        assert in_discord() == ([] if minute == 0 else ["Olenka"])

    assert in_telegram() == ["Olenka"]


@pytest.mark.parametrize("setting", [Setting.TELEGRAM, Setting.DISCORD])
async def test_disabled_target_catches_up_when_enabled(
    twitch, db, poller, in_telegram, in_discord, setting
):
    twitch.live = [live(OLENKA, title=WITH)]
    sent = {Setting.TELEGRAM: in_telegram, Setting.DISCORD: in_discord}[setting]

    await db.set_setting(setting, False)
    await poller.check(NOW)
    assert sent() == []

    await db.set_setting(setting, True)
    await poller.check(NOW + minutes(1))
    await poller.check(NOW + minutes(2))
    assert sent() == ["Olenka"]


async def test_disabled_filter_lets_every_stream_to_discord(twitch, db, poller, in_discord):
    await db.set_filter_words(WORDS)
    twitch.live = [live(OLENKA, title=WITHOUT)]
    await poller.check(NOW)
    assert in_discord() == []

    await db.set_setting(Setting.WORD_FILTER, False)
    await poller.check(NOW + minutes(1))
    assert in_discord() == ["Olenka"]


async def test_new_word_applies_to_running_streams(twitch, db, poller, in_discord):
    await db.set_filter_words(("вишня",))
    twitch.live = [live(OLENKA, title="Вишня цвіте"), live(TARAS, title=WITH)]
    await poller.check(NOW)
    assert in_discord() == ["Olenka"]

    await db.set_filter_words(WORDS)
    await poller.check(NOW + minutes(1))
    assert in_discord() == ["Olenka", "Taras"]


# Twitch не відповідає


async def test_twitch_failure_does_not_end_streams(twitch, db, poller, in_telegram):
    twitch.live = [live(OLENKA)]
    await poller.check(NOW)
    twitch.broken = lambda request: httpx.Response(503)
    await poller.check(NOW + minutes(1))

    assert (await db.latest_broadcasts())["101"].offline_since is None
    assert in_telegram() == ["Olenka"]


async def test_partial_answer_is_ignored(twitch, db, poller, in_telegram):
    for number in range(1000, 1100):
        await db.add_streamer(Streamer(str(number), f"user{number}", f"User{number}"))
    twitch.live = [live(OLENKA), live(TARAS)]
    twitch.broken = lambda request: (
        httpx.Response(503) if len(twitch.asked("/helix/streams")) == 2 else None
    )

    await poller.check(NOW)
    assert in_telegram() == []
    assert await db.latest_broadcasts() == {}

    await poller.check(NOW + minutes(1))
    assert in_telegram() == ["Olenka", "Taras"]


# Telegram або Discord не приймає сповіщення


async def test_telegram_failure_is_retried_and_does_not_touch_discord(
    twitch, telegram, poller, in_telegram, in_discord
):
    twitch.live = [live(OLENKA, title=WITH)]
    failure = telegram.on(SendPhoto).raises(TelegramServerError)

    await poller.check(NOW)
    assert (in_telegram(), in_discord()) == ([], ["Olenka"])

    failure.cancel()
    await poller.check(NOW + minutes(1))
    await poller.check(NOW + minutes(2))
    assert (in_telegram(), in_discord()) == (["Olenka"], ["Olenka"])


async def test_discord_failure_is_retried_and_does_not_touch_telegram(
    twitch, discord, poller, in_telegram, in_discord
):
    twitch.live = [live(OLENKA, title=WITH)]
    discord.broken = lambda request: httpx.Response(500)

    await poller.check(NOW)
    assert (in_telegram(), in_discord()) == (["Olenka"], [])

    discord.broken = None
    await poller.check(NOW + minutes(1))
    await poller.check(NOW + minutes(2))
    assert (in_telegram(), in_discord()) == (["Olenka"], ["Olenka"])


async def test_unknown_outcome_is_not_repeated(twitch, telegram, discord, poller):
    """Відповідь загубилася, а сповіщення могло дійти: друге було б дублем."""
    twitch.live = [live(OLENKA, title=WITH)]
    lost = TelegramNetworkError(SendPhoto(chat_id=CHANNEL_ID, photo="x"), "Request timeout error")
    lost.original = TimeoutError()
    telegram.on(SendPhoto).raises(lost)

    def lost_answer(request):
        raise httpx.ReadTimeout("", request=request)

    discord.broken = lost_answer

    for minute in range(3):
        await poller.check(NOW + minutes(minute))

    assert telegram.calls.count(SendPhoto) == 1
    assert telegram.calls.count(SendMessage) == 0
    assert len(discord.requests) == 1


async def test_silent_telegram_does_not_lose_every_new_stream(
    twitch, telegram, poller, in_telegram, in_discord
):
    """Telegram завис: зайвих спроб у цій перевірці немає, решта стрімів чекає наступної."""
    twitch.live = [live(OLENKA), live(TARAS)]
    lost = TelegramNetworkError(SendPhoto(chat_id=CHANNEL_ID, photo="x"), "Request timeout error")
    lost.original = TimeoutError()
    telegram.on(SendPhoto).raises(lost, times=1)

    await poller.check(NOW)
    assert telegram.calls.count(SendPhoto) == 1
    assert in_discord() == ["Olenka", "Taras"]

    await poller.check(NOW + minutes(1))
    assert in_telegram() == ["Taras"]


async def test_unreachable_discord_is_asked_once_per_check(twitch, discord, poller, in_discord):
    twitch.live = [live(OLENKA), live(TARAS)]

    def unreachable(request):
        raise httpx.ConnectTimeout("", request=request)

    discord.broken = unreachable
    await poller.check(NOW)
    assert len(discord.requests) == 1

    discord.broken = None
    await poller.check(NOW + minutes(1))
    assert in_discord() == ["Olenka", "Taras"]


async def test_failure_with_one_stream_does_not_stop_the_others(
    twitch, poller, in_telegram, monkeypatch, caplog
):
    async def load(http, thumbnail_url, now):
        if "olenka" in thumbnail_url:
            raise ValueError("помилка в коді")

    monkeypatch.setattr("bot.poller.load_preview", load)
    twitch.live = [live(OLENKA), live(TARAS, thumbnail_url="https://static-cdn.jtvnw.net/taras")]

    await poller.check(NOW)

    assert in_telegram() == ["Taras"]
    assert "olenka_ua" in caplog.text


async def test_stop_in_the_middle_of_sending_does_not_make_duplicate(
    twitch, db, make_poller, in_telegram
):
    class Stopped:
        async def send(self, stream, preview):
            raise asyncio.CancelledError

    await db.add_streamer(OLENKA)
    twitch.live = [live(OLENKA)]
    with pytest.raises(asyncio.CancelledError):
        await make_poller(db, telegram=Stopped()).check(NOW)

    await make_poller(db).check(NOW + minutes(1))

    assert in_telegram() == []


async def test_unexpected_error_does_not_stop_other_notifications(
    twitch, db, make_poller, in_discord
):
    class Broken:
        calls = 0

        async def send(self, stream, preview):
            self.calls += 1
            raise ValueError("помилка в коді")

    broken = Broken()
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)
    twitch.live = [live(OLENKA, title=WITH), live(TARAS, title=WITH)]
    poller = make_poller(db, telegram=broken)

    await poller.check(NOW)
    await poller.check(NOW + minutes(1))

    assert in_discord() == ["Olenka", "Taras"]
    assert broken.calls == 2  # по разу на стрім: чи дійшло, невідомо


async def test_flood_limit_pauses_only_that_target(
    twitch, telegram, poller, in_telegram, in_discord
):
    twitch.live = [live(OLENKA, title=WITH), live(TARAS, title=WITH)]
    method = SendPhoto(chat_id=CHANNEL_ID, photo="x")
    telegram.on(SendPhoto).raises(
        TelegramRetryAfter(method, "Too Many Requests", retry_after=90), times=1
    )

    await poller.check(NOW)
    assert telegram.calls.count(SendPhoto) == 1  # про другий стрім уже не пробував
    await poller.check(NOW + minutes(1))
    assert telegram.calls.count(SendPhoto) == 1  # 90 секунд ще не минуло
    assert in_discord() == ["Olenka", "Taras"]

    await poller.check(NOW + minutes(2))
    assert in_telegram() == ["Olenka", "Taras"]


async def test_deleted_webhook_is_left_alone(twitch, discord, poller, in_telegram, caplog):
    twitch.live = [live(OLENKA, title=WITH), live(TARAS, title=WITH)]
    discord.broken = lambda request: httpx.Response(404, json={"message": "Unknown Webhook"})

    for minute in range(3):
        await poller.check(NOW + minutes(minute))

    assert len(discord.requests) == 1
    assert in_telegram() == ["Olenka", "Taras"]
    [error] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert "вебхук Discord видалено" in error.getMessage()


# Discord: бот замість вебхука


async def test_discord_bot_announces_stream_once(twitch, poller_with_discord_bot, in_discord):
    twitch.live = [live(OLENKA), live(TARAS)]

    for minute in range(3):
        await poller_with_discord_bot.check(NOW + minutes(minute))

    assert in_discord() == ["Olenka", "Taras"]


async def test_discord_bot_writes_as_soon_as_it_gets_rights(
    twitch, discord, poller_with_discord_bot, in_telegram, in_discord
):
    twitch.live = [live(OLENKA)]
    discord.broken = lambda request: httpx.Response(403, json={"code": 50013})

    for minute in range(2):
        await poller_with_discord_bot.check(NOW + minutes(minute))
    assert len(discord.requests) == 2
    assert in_telegram() == ["Olenka"]

    discord.broken = None
    await poller_with_discord_bot.check(NOW + minutes(2))
    assert in_discord() == ["Olenka"]


async def test_discord_bot_with_wrong_token_is_left_alone(
    twitch, discord, poller_with_discord_bot, in_telegram, caplog
):
    twitch.live = [live(OLENKA), live(TARAS)]
    discord.broken = lambda request: httpx.Response(401, json={"message": "401: Unauthorized"})

    for minute in range(3):
        await poller_with_discord_bot.check(NOW + minutes(minute))

    assert len(discord.requests) == 1
    assert in_telegram() == ["Olenka", "Taras"]
    [error] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert "DISCORD_BOT_TOKEN" in error.getMessage()


# Прев'ю


async def test_missing_preview_does_not_stop_notification(twitch, channel, discord, poller):
    twitch.has_previews = False
    twitch.live = [live(OLENKA, title=WITH)]

    await poller.check(NOW)

    assert not channel.messages[0].photo
    assert "image" not in discord.messages[0].embed


async def test_preview_is_loaded_once_for_both_targets(twitch, channel, discord, poller):
    twitch.live = [live(OLENKA, title=WITH)]

    for minute in range(3):
        await poller.check(NOW + minutes(minute))

    assert channel.messages[0].photo
    assert discord.messages[0].files.keys() == {"preview.jpg"}
    assert len(twitch.previews_asked()) == 1


# Журнал


async def test_secrets_do_not_get_into_log(twitch, discord, any_poller, caplog):
    twitch.live = [live(OLENKA, title=WITH)]

    def fail(request):
        sent = f"{request.url} {request.headers.get('Authorization')}"
        raise httpx.ReadTimeout(f"збій {sent}", request=request)

    for broken in [
        fail,
        lambda request: httpx.Response(500, text=str(request.url)),
        lambda request: httpx.Response(404, text=str(request.url)),
    ]:
        discord.broken = broken
        twitch.live = [live(OLENKA, title=WITH, stream_id=str(broken), started_at=NOW)]
        await any_poller.check(NOW)
    twitch.broken = fail
    await any_poller.check(NOW)

    own = [record for record in caplog.records if record.name.startswith("bot.")]
    assert own
    for record in own:
        for secret in ("webhook-secret", "discord-secret", "client-secret"):
            assert secret not in caplog.handler.format(record)


# Розклад


class FakeTime:
    """Час, який іде лише тоді, коли бот чекає або перевіряє."""

    def __init__(self, stop_after: int) -> None:
        self.now = 0.0
        self.checks: list[float] = []
        self._stop_after = stop_after

    def clock(self) -> float:
        return self.now

    async def wait(self, stop: asyncio.Event, seconds: float) -> None:
        assert not stop.is_set(), "після зупинки перевірок бути не може"
        self.now += seconds
        if len(self.checks) == self._stop_after:
            stop.set()


@pytest.mark.parametrize(
    ("check_takes", "starts"), [(0, [0, 60, 120]), (25, [0, 60, 120]), (70, [0, 70, 140])]
)
async def test_checks_go_every_sixty_seconds(poller, monkeypatch, check_takes, starts):
    time = FakeTime(stop_after=3)

    async def check(now):
        time.checks.append(time.now)
        time.now += check_takes

    monkeypatch.setattr(poller, "check", check)
    await poller.run(asyncio.Event(), clock=time.clock, wait=time.wait)

    assert time.checks == starts


async def test_failed_check_does_not_stop_the_schedule(poller, monkeypatch):
    time = FakeTime(stop_after=3)

    async def check(now):
        time.checks.append(time.now)
        raise ValueError("помилка в коді")

    monkeypatch.setattr(poller, "check", check)
    await poller.run(asyncio.Event(), clock=time.clock, wait=time.wait)

    assert time.checks == [0, 60, 120]


async def test_stop_does_not_wait_for_next_check(twitch, poller, telegram, channel):
    twitch.live = [live(OLENKA, started_at=NOW)]
    stop = asyncio.Event()
    running = asyncio.create_task(poller.run(stop))

    async with asyncio.timeout(5):
        await telegram.wait_for_message_in(channel)
        stop.set()
        await running


async def test_stop_lets_current_check_finish(poller, monkeypatch):
    stop = asyncio.Event()
    finished = []

    async def check(now):
        stop.set()
        await asyncio.sleep(0)
        finished.append(now)

    monkeypatch.setattr(poller, "check", check)
    async with asyncio.timeout(5):
        await poller.run(stop)

    assert len(finished) == 1
    assert finished[0].utcoffset() == timedelta(0)
