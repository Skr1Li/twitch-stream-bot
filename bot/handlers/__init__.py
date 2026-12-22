"""Команди й кнопки бота. Кому що дозволено, видно з таблиці _COMMANDS."""

from aiogram import Dispatcher, F
from aiogram.enums import ChatType
from aiogram.filters import Command

from bot.access import Access, Role
from bot.db import Database
from bot.handlers import admin, common, streamers
from bot.handlers.guard import RoleGuard
from bot.twitch import TwitchClient

_COMMANDS = [
    ("start", Role.GUEST, common.start),
    ("add", Role.MODERATOR, streamers.add),
    ("remove", Role.MODERATOR, streamers.remove),
    ("list", Role.MODERATOR, streamers.show_list),
    ("check", Role.MODERATOR, streamers.check),
    ("filter", Role.ADMIN, admin.set_filter),
    ("settings", Role.ADMIN, admin.show_settings),
    ("addmod", Role.ADMIN, admin.add_moderator),
    ("delmod", Role.ADMIN, admin.remove_moderator),
    ("mods", Role.ADMIN, admin.show_moderators),
]


def create_dispatcher(db: Database, twitch: TwitchClient, access: Access) -> Dispatcher:
    dispatcher = Dispatcher(db=db, twitch=twitch, access=access)

    # У групах і каналах бот мовчить
    dispatcher.message.filter(F.chat.type == ChatType.PRIVATE)
    dispatcher.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

    guard = RoleGuard(access)
    dispatcher.message.middleware(guard)
    dispatcher.callback_query.middleware(guard)

    for name, role, handler in _COMMANDS:
        dispatcher.message.register(handler, Command(name, ignore_case=True), flags={"role": role})
    dispatcher.callback_query.register(
        admin.change_setting, admin.SettingButton.filter(), flags={"role": Role.ADMIN}
    )
    return dispatcher
