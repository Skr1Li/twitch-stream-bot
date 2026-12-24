"""Запуск: зрозумілі пояснення замість помилок у коді й журнал без секретів."""

import logging

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
from aiogram.methods import GetMe

from bot.__main__ import main, setup_logging
from bot.models import Target
from bot.notify_discord import DiscordBotNotifier, DiscordWebhookNotifier
from bot.notify_telegram import create_session
from bot.poller import Poller
from bot.twitch import TwitchAccessDenied, TwitchClient, TwitchError
from tests.factories import live
from tests.fakes import DISCORD_BOT_TOKEN, DISCORD_CHANNEL_ID, WEBHOOK_URL, client_for
from tests.test_config import VALID, VALID_BOT


@pytest.fixture(autouse=True)
def restore_logging():
    levels = {name: logging.getLogger(name).level for name in (None, "httpx", "httpcore")}
    yield
    for name, level in levels.items():
        logging.getLogger(name).setLevel(level)


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name, value in VALID.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))


def test_wrong_settings_are_explained(env, monkeypatch):
    monkeypatch.delenv("ADMIN_IDS")

    with pytest.raises(SystemExit, match="ADMIN_IDS"):
        main()


@pytest.mark.parametrize("place", ["file/bot.db", "file"], ids=["папки немає", "не база"])
def test_unusable_database_is_explained(env, monkeypatch, tmp_path, place):
    (tmp_path / "file").write_text("це не база")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / place))

    with pytest.raises(SystemExit, match="DATABASE_PATH"):
        main()


@pytest.mark.parametrize(
    ("error", "explanation"),
    [
        (TelegramUnauthorizedError(GetMe(), "Unauthorized"), "TELEGRAM_BOT_TOKEN"),
        (TelegramNetworkError(GetMe(), "ClientConnectorError"), "Немає зв'язку з Telegram"),
    ],
)
def test_telegram_refusal_is_explained(env, monkeypatch, error, explanation):
    async def refuse(self):
        raise error

    monkeypatch.setattr(Bot, "me", refuse)

    with pytest.raises(SystemExit, match=explanation):
        main()


@pytest.fixture
def polling(monkeypatch):
    """Telegram приймає токен. Список показує, чи дійшло до роботи з командами."""
    started = []

    async def accept(self):
        return None

    async def delete_webhook(self):
        started.append("вебхук знято")

    async def start_polling(self, *bots, **options):
        started.append("команди")

    monkeypatch.setattr(Bot, "me", accept)
    monkeypatch.setattr(Bot, "delete_webhook", delete_webhook)
    monkeypatch.setattr(Dispatcher, "start_polling", start_polling)
    return started


def twitch_answers_with(error, monkeypatch):
    async def fail(self):
        raise error

    monkeypatch.setattr(TwitchClient, "renew_token", fail)


def test_wrong_twitch_secret_is_explained(env, monkeypatch, polling):
    twitch_answers_with(TwitchAccessDenied("перевірте TWITCH_CLIENT_SECRET"), monkeypatch)

    with pytest.raises(SystemExit, match="TWITCH_CLIENT_SECRET"):
        main()
    assert not polling


def test_bot_starts_even_if_twitch_is_down(env, monkeypatch, polling):
    twitch_answers_with(TwitchError("Twitch не відповідає"), monkeypatch)

    main()

    assert "команди" in polling


def test_bot_uses_connection_that_gives_up_early(env, monkeypatch, polling):
    twitch_answers_with(TwitchError("Twitch не відповідає"), monkeypatch)
    session = create_session()
    monkeypatch.setattr("bot.__main__.create_session", lambda: session)
    used = []

    async def me(self):
        used.append(self.session)

    monkeypatch.setattr(Bot, "me", me)

    main()

    assert used == [session]


@pytest.mark.parametrize(
    ("settings", "expected"),
    [(VALID, DiscordWebhookNotifier), (VALID_BOT, DiscordBotNotifier)],
    ids=["вебхук", "бот"],
)
def test_discord_is_written_the_way_settings_say(env, monkeypatch, polling, settings, expected):
    twitch_answers_with(TwitchError("Twitch не відповідає"), monkeypatch)
    for name in {**VALID, **VALID_BOT}:
        monkeypatch.setenv(name, settings.get(name, ""))
    used = []

    class SpyPoller(Poller):
        def __init__(self, db, twitch, http, notifiers):
            used.append(type(notifiers[Target.DISCORD]))
            super().__init__(db, twitch, http, notifiers)

    monkeypatch.setattr("bot.__main__.Poller", SpyPoller)

    main()

    assert used == [expected]


def test_old_webhook_does_not_block_commands(env, monkeypatch, polling):
    """Поки в бота є вебхук від іншого сервісу, Telegram не віддає команди."""
    twitch_answers_with(TwitchError("Twitch не відповідає"), monkeypatch)

    main()

    assert polling == ["вебхук знято", "команди"]


async def test_log_does_not_show_discord_secrets(discord, caplog):
    caplog.set_level(logging.DEBUG)
    setup_logging()

    async with client_for(discord) as http:
        await DiscordWebhookNotifier(http, WEBHOOK_URL).send(live(), None)
        await DiscordBotNotifier(http, DISCORD_BOT_TOKEN, DISCORD_CHANNEL_ID).send(live(), None)

    assert len(discord.messages) == 2
    assert "webhook-secret" not in caplog.text
    assert "discord-secret" not in caplog.text
