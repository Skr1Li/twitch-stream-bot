"""Читає налаштування з оточення й перевіряє їх до запуску. Опис змінних є в .env.example."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

# Яким має бути значення і як сказати про це людині
_RULES = {
    "TELEGRAM_BOT_TOKEN": (r"\d+:[\w-]+", "токен від @BotFather, наприклад 123456789:AbCdEf"),
    "TELEGRAM_CHANNEL_ID": (r"-\d+|@\w+", "@назва_каналу або числовий ID, що починається з -100"),
    "ADMIN_IDS": (
        r"\d+(?:[\s,]+\d+)*[\s,]*",
        "числові Telegram ID через кому, наприклад 123456789, 987654321",
    ),
    "TWITCH_CLIENT_ID": (r"\w+", "Client ID застосунку Twitch"),
    "TWITCH_CLIENT_SECRET": (r"\w+", "Client Secret застосунку Twitch"),
    "DISCORD_WEBHOOK_URL": (
        r"https://(?:\w+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+(?:\?\S*)?",
        "адреса, що починається з https://discord.com/api/webhooks/",
    ),
}


class ConfigError(Exception):
    """Налаштування заповнено неправильно. Текст показують людині, секретів у ньому немає."""


@dataclass(frozen=True, slots=True)
class Config:
    telegram_token: str = field(repr=False)
    channel_id: int | str
    admin_ids: frozenset[int]
    twitch_client_id: str
    twitch_client_secret: str = field(repr=False)
    discord_webhook_url: str = field(repr=False)
    database_path: Path


def load_config(env: Mapping[str, str]) -> Config:
    # docker --env-file лишає лапки навколо значення, тому прибираємо їх самі
    values = {name: env.get(name, "").strip().strip("\"'") for name in _RULES}
    problems = [
        f"{name}: {'неправильне значення' if values[name] else 'немає значення'}. Потрібно: {hint}"
        for name, (pattern, hint) in _RULES.items()
        if not re.fullmatch(pattern, values[name], re.ASCII)
    ]
    if problems:
        text = "Бот не запустився. Виправте у файлі .env:\n" + "\n".join(problems)
        if not any(values.values()):
            text += "\n\nСхоже, .env не підключено. Команда запуску є в README.md"
        raise ConfigError(text)

    channel = values["TELEGRAM_CHANNEL_ID"]
    return Config(
        telegram_token=values["TELEGRAM_BOT_TOKEN"],
        channel_id=channel if channel.startswith("@") else int(channel),
        admin_ids=frozenset(int(number) for number in re.findall(r"\d+", values["ADMIN_IDS"])),
        twitch_client_id=values["TWITCH_CLIENT_ID"],
        twitch_client_secret=values["TWITCH_CLIENT_SECRET"],
        discord_webhook_url=values["DISCORD_WEBHOOK_URL"],
        database_path=Path(env.get("DATABASE_PATH") or "data/bot.db"),
    )
