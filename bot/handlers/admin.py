"""Команди адміна: /filter, /settings, /addmod, /delmod, /mods."""

import re
from contextlib import suppress

from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandObject
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import texts
from bot.access import Access, Role
from bot.db import Database
from bot.handlers.common import reply
from bot.models import Setting, Settings
from bot.title_filter import parse_words


class SettingButton(CallbackData, prefix="setting"):
    """Кнопка несе нове значення, а не «перемкни», тому повторне натискання нічого не псує."""

    setting: Setting
    enabled: bool


async def set_filter(message: Message, command: CommandObject, db: Database) -> None:
    if not command.args:
        await reply(message, texts.filter_state(await db.get_settings()))
        return
    # Довгий вираз будується секундами, і весь цей час бот стоїть
    if len(command.args) > texts.MAX_FILTER:
        await reply(message, texts.FILTER_TOO_LONG)
        return
    words = parse_words(command.args)
    if not words:
        await reply(message, texts.FILTER_NEEDS_LETTERS)
        return
    await db.set_filter_words(words)
    await db.set_setting(Setting.WORD_FILTER, True)
    await reply(message, texts.filter_saved(words))


async def show_settings(message: Message, db: Database) -> None:
    settings = await db.get_settings()
    await reply(message, texts.settings(settings.filter_words), _keyboard(settings))


async def change_setting(
    callback: CallbackQuery, callback_data: SettingButton, db: Database
) -> None:
    setting, enabled = callback_data.setting, callback_data.enabled
    if setting is Setting.WORD_FILTER and not (await db.get_settings()).filter_words:
        await callback.answer(texts.FILTER_NEEDS_WORD, show_alert=True)
        return
    await db.set_setting(setting, enabled)
    # Telegram відмовляє, якщо кнопки вже такі, як треба, або повідомлення надто старе
    with suppress(TelegramBadRequest):
        await callback.bot.edit_message_reply_markup(
            chat_id=callback.message.chat.id,
            message_id=callback.message.message_id,
            reply_markup=_keyboard(await db.get_settings()),
        )
    await callback.answer(texts.setting_changed(setting, enabled=enabled))


async def add_moderator(
    message: Message, command: CommandObject, db: Database, access: Access
) -> None:
    telegram_id = _parse_telegram_id(command.args)
    if telegram_id is None:
        text = texts.moderator_usage("addmod")
    elif await access.role_of(telegram_id) is Role.ADMIN:
        text = texts.already_admin(telegram_id)
    elif await db.add_moderator(telegram_id):
        text = texts.moderator_added(telegram_id)
    else:
        text = texts.already_moderator(telegram_id)
    await reply(message, text)


async def remove_moderator(message: Message, command: CommandObject, db: Database) -> None:
    telegram_id = _parse_telegram_id(command.args)
    if telegram_id is None:
        text = texts.moderator_usage("delmod")
    elif await db.remove_moderator(telegram_id):
        text = texts.moderator_removed(telegram_id)
    else:
        text = texts.not_a_moderator(telegram_id)
    await reply(message, text)


async def show_moderators(message: Message, db: Database) -> None:
    await reply(message, texts.moderators(await db.list_moderators()))


def _keyboard(settings: Settings) -> InlineKeyboardMarkup:
    """По кнопці на налаштування: напис показує, що є зараз, натискання змінює на протилежне."""
    states = {
        Setting.TELEGRAM: settings.telegram,
        Setting.DISCORD: settings.discord,
        Setting.WORD_FILTER: bool(settings.active_words),
    }
    rows = []
    for setting, enabled in states.items():
        button = InlineKeyboardButton(
            text=texts.setting_button(setting, enabled=enabled),
            callback_data=SettingButton(setting=setting, enabled=not enabled).pack(),
        )
        rows.append([button])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _parse_telegram_id(text: str | None) -> int | None:
    return int(text) if text and re.fullmatch(r"[1-9][0-9]{0,15}", text.strip()) else None
