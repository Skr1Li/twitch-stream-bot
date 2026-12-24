"""Запуск бота: python -m bot."""

import asyncio
import logging
import os
import sys

import httpx
from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError, TelegramNotFound, TelegramUnauthorizedError

from bot.access import Access
from bot.config import Config, ConfigError, load_config
from bot.db import DatabaseUnavailable, open_database
from bot.delivery import Notifier
from bot.handlers import create_dispatcher
from bot.models import Target
from bot.notify_discord import DiscordBotNotifier, DiscordWebhookNotifier
from bot.notify_telegram import TelegramNotifier, create_session
from bot.poller import Poller
from bot.twitch import TwitchAccessDenied, TwitchClient, TwitchError

_log = logging.getLogger(__name__)

# Скільки секунд чекати відповіді Twitch і Discord
_HTTP_TIMEOUT = 15
# Скільки секунд дати початим командам на завершення, коли бота зупиняють
_SHUTDOWN_TIMEOUT = 5


def main() -> None:
    setup_logging()
    try:
        asyncio.run(_run(load_config(os.environ)))
    except ConfigError as error:
        sys.exit(str(error))
    except DatabaseUnavailable as error:
        sys.exit(f"Не вдалося відкрити базу. Перевірте DATABASE_PATH і права на папку. {error}")
    except (TelegramUnauthorizedError, TelegramNotFound):
        sys.exit("Telegram не прийняв TELEGRAM_BOT_TOKEN. Візьміть токен у @BotFather ще раз")
    except TelegramNetworkError as error:
        sys.exit(f"Немає зв'язку з Telegram: {error.message}")
    except TwitchAccessDenied as error:
        sys.exit(f"{error}. Візьміть їх на dev.twitch.tv/console/apps")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # На рівні INFO httpx друкує повні адреси, а в адресі вебхука є секрет
    logging.getLogger("httpx").setLevel(logging.WARNING)


async def _run(config: Config) -> None:
    async with (
        Bot(config.telegram_token, session=create_session()) as bot,
        open_database(config.database_path) as db,
        httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as http,
    ):
        twitch = TwitchClient(http, config.twitch_client_id, config.twitch_client_secret)
        dispatcher = create_dispatcher(db, twitch, Access(db, config.admin_ids))
        poller = Poller(
            db,
            twitch,
            http,
            {
                Target.TELEGRAM: TelegramNotifier(bot, config.channel_id),
                Target.DISCORD: _discord_notifier(http, config),
            },
        )
        await _check_tokens(bot, twitch)
        # Поки в бота є вебхук від іншого сервісу, Telegram не віддає команди
        await bot.delete_webhook()

        stop = asyncio.Event()
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(poller.run(stop))
            # Працює, доки процес не попросять зупинитися (Ctrl+C або docker stop)
            await dispatcher.start_polling(
                bot, close_bot_session=False, tasks_shutdown_timeout=_SHUTDOWN_TIMEOUT
            )
            stop.set()


def _discord_notifier(http: httpx.AsyncClient, config: Config) -> Notifier:
    if config.discord_webhook_url is not None:
        return DiscordWebhookNotifier(http, config.discord_webhook_url)
    return DiscordBotNotifier(http, config.discord_bot_token, config.discord_channel_id)


async def _check_tokens(bot: Bot, twitch: TwitchClient) -> None:
    """Неправильний токен має бути видно одразу, а не під час першого стріму."""
    await bot.me()
    try:
        await twitch.renew_token()
    except TwitchAccessDenied:
        raise
    except TwitchError as error:
        _log.warning("Токен Twitch поки не отримано: %s", error)


if __name__ == "__main__":
    main()
