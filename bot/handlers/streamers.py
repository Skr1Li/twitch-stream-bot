"""Команди про стрімерів: /add, /remove, /list, /check."""

import logging

from aiogram.filters import CommandObject
from aiogram.types import Message

from bot import texts
from bot.db import Database
from bot.handlers.common import reply
from bot.title_filter import mentions_korytsia
from bot.twitch import TwitchClient, TwitchError, parse_login

_log = logging.getLogger(__name__)


async def add(message: Message, command: CommandObject, db: Database, twitch: TwitchClient) -> None:
    if not command.args:
        await reply(message, texts.ADD_USAGE)
        return
    login = parse_login(command.args)
    if login is None:
        await reply(message, texts.not_a_channel(command.args, texts.ADD_USAGE))
        return

    try:
        streamer = await twitch.get_user(login)
    except TwitchError as error:
        _log.warning("/add не спрацював: %s", error)
        await reply(message, texts.ADD_TWITCH_DOWN)
        return
    if streamer is None:
        await reply(message, texts.no_such_channel(login))
        return

    if await db.add_streamer(streamer):
        await reply(message, texts.added(streamer))
    else:
        # Канал той самий, але нік міг змінитися
        await db.rename_streamer(streamer.user_id, login=streamer.login, name=streamer.name)
        await reply(message, texts.already_added(streamer))


async def remove(message: Message, command: CommandObject, db: Database) -> None:
    if not command.args:
        await reply(message, texts.REMOVE_USAGE)
        return
    login = parse_login(command.args)
    if login is None:
        await reply(message, texts.not_a_channel(command.args, texts.REMOVE_USAGE))
        return

    streamer = await db.remove_streamer(login)
    await reply(message, texts.removed(streamer) if streamer else texts.not_in_list(login))


async def show_list(message: Message, db: Database, twitch: TwitchClient) -> None:
    streamers = await db.list_streamers()
    if not streamers:
        await reply(message, texts.LIST_EMPTY)
        return

    try:
        live = await twitch.get_streams([streamer.user_id for streamer in streamers])
    except TwitchError as error:
        _log.warning("/list без Twitch: %s", error)
        await reply(message, texts.streamers_without_twitch(streamers))
        return
    on_air = [live[streamer.user_id] for streamer in streamers if streamer.user_id in live]
    offline = [streamer for streamer in streamers if streamer.user_id not in live]
    await reply(message, texts.streamers(on_air, offline))


async def check(message: Message, command: CommandObject, db: Database) -> None:
    if not command.args:
        await reply(message, texts.CHECK_USAGE)
        return
    settings = await db.get_settings()
    await reply(
        message,
        texts.check(
            command.args,
            passes=mentions_korytsia(command.args),
            filter_enabled=settings.korytsia_filter,
        ),
    )
