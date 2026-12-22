"""Налаштування з .env: бот або стартує з правильними, або каже, яку змінну виправити."""

from pathlib import Path

import pytest

from bot.config import ConfigError, load_config

VALID = {
    "TELEGRAM_BOT_TOKEN": "123456789:telegram-secret",
    "TELEGRAM_CHANNEL_ID": "-1001234567890",
    "ADMIN_IDS": "111,222",
    "TWITCH_CLIENT_ID": "twitchclientid",
    "TWITCH_CLIENT_SECRET": "twitchsecret",
    "DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/123456789/webhook-secret",
}


def test_valid_settings_are_read():
    config = load_config(VALID)

    assert config.telegram_token == "123456789:telegram-secret"
    assert config.channel_id == -1001234567890
    assert config.admin_ids == {111, 222}
    assert config.twitch_client_id == "twitchclientid"
    assert config.twitch_client_secret == "twitchsecret"
    assert config.discord_webhook_url == "https://discord.com/api/webhooks/123456789/webhook-secret"
    assert config.database_path == Path("data/bot.db")


@pytest.mark.parametrize("name", VALID)
@pytest.mark.parametrize("value", [None, "", "   "], ids=["немає", "порожня", "пробіли"])
def test_missing_variable_is_named(name, value):
    env = {**VALID, name: value} if value is not None else {**VALID}
    if value is None:
        del env[name]

    with pytest.raises(ConfigError) as error:
        load_config(env)

    assert [other for other in VALID if other in str(error.value)] == [name]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("TELEGRAM_BOT_TOKEN", "просто слова"),
        ("TELEGRAM_BOT_TOKEN", "telegram-secret"),
        ("TELEGRAM_CHANNEL_ID", "1234567890"),
        ("TELEGRAM_CHANNEL_ID", "https://t.me/mychannel"),
        ("ADMIN_IDS", "@olenka"),
        ("ADMIN_IDS", "111, olenka"),
        ("ADMIN_IDS", ","),
        ("TWITCH_CLIENT_ID", "два слова"),
        ("TWITCH_CLIENT_SECRET", "secret # коментар"),
        ("DISCORD_WEBHOOK_URL", "https://discord.com/channels/123/456"),
        ("DISCORD_WEBHOOK_URL", "https://example.com/api/webhooks/123456789/webhook-secret"),
        ("DISCORD_WEBHOOK_URL", "http://discord.com/api/webhooks/123456789/webhook-secret"),
    ],
)
def test_wrong_variable_is_named_without_its_value(name, value):
    with pytest.raises(ConfigError) as error:
        load_config({**VALID, name: value})

    assert [other for other in VALID if other in str(error.value)] == [name]
    assert "secret" not in str(error.value)


def test_all_problems_are_named_at_once():
    with pytest.raises(ConfigError) as error:
        load_config({**VALID, "ADMIN_IDS": "", "TELEGRAM_CHANNEL_ID": "канал"})

    assert "ADMIN_IDS" in str(error.value)
    assert "TELEGRAM_CHANNEL_ID" in str(error.value)


@pytest.mark.parametrize(
    ("name", "value", "field", "expected"),
    [
        ("TELEGRAM_CHANNEL_ID", "@my_channel", "channel_id", "@my_channel"),
        ("TELEGRAM_CHANNEL_ID", ' "-1001234567890" ', "channel_id", -1001234567890),
        ("ADMIN_IDS", "111", "admin_ids", {111}),
        # README.md радить нуль, поки людина не знає свого ID
        ("ADMIN_IDS", "0", "admin_ids", {0}),
        ("ADMIN_IDS", "111, 222 ,333,", "admin_ids", {111, 222, 333}),
        ("TWITCH_CLIENT_ID", "'twitchclientid'", "twitch_client_id", "twitchclientid"),
        (
            "DISCORD_WEBHOOK_URL",
            "https://canary.discord.com/api/v10/webhooks/1/x-_X?thread_id=2",
            "discord_webhook_url",
            "https://canary.discord.com/api/v10/webhooks/1/x-_X?thread_id=2",
        ),
        ("DATABASE_PATH", "/data/bot.db", "database_path", Path("/data/bot.db")),
    ],
)
def test_other_correct_spellings_are_accepted(name, value, field, expected):
    assert getattr(load_config({**VALID, name: value}), field) == expected


def test_printed_config_has_no_secrets():
    printed = repr(load_config(VALID))

    for secret in ("telegram-secret", "twitchsecret", "webhook-secret"):
        assert secret not in printed


def test_example_file_lists_every_variable():
    example = Path(__file__).parent.parent / ".env.example"
    lines = example.read_text(encoding="utf-8").splitlines()
    names = [line.partition("=")[0] for line in lines if line and not line.startswith("#")]

    assert sorted(names) == sorted(VALID)
