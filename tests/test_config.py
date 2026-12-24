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


# Те саме, але в Discord пише бот, а не вебхук
VALID_BOT = {
    **{name: value for name, value in VALID.items() if name != "DISCORD_WEBHOOK_URL"},
    "DISCORD_BOT_TOKEN": "MTIzNDU2.Gabcde.discord-secret",
    "DISCORD_CHANNEL_ID": "1234567890123456789",
}
EVERY_NAME = {**VALID, **VALID_BOT}


def test_valid_settings_are_read():
    config = load_config(VALID)

    assert config.telegram_token == "123456789:telegram-secret"
    assert config.channel_id == -1001234567890
    assert config.admin_ids == {111, 222}
    assert config.twitch_client_id == "twitchclientid"
    assert config.twitch_client_secret == "twitchsecret"
    assert config.discord_webhook_url == "https://discord.com/api/webhooks/123456789/webhook-secret"
    assert config.discord_bot_token is None
    assert config.discord_channel_id is None
    assert config.database_path == Path("data/bot.db")


def test_discord_bot_is_read_instead_of_webhook():
    config = load_config({**VALID_BOT, "DISCORD_WEBHOOK_URL": ""})

    assert config.discord_bot_token == "MTIzNDU2.Gabcde.discord-secret"
    assert config.discord_channel_id == 1234567890123456789
    assert config.discord_webhook_url is None


@pytest.mark.parametrize("missing", ["DISCORD_BOT_TOKEN", "DISCORD_CHANNEL_ID"])
def test_half_of_discord_bot_is_not_enough(missing):
    with pytest.raises(ConfigError) as error:
        load_config({**VALID_BOT, missing: ""})

    assert [name for name in EVERY_NAME if name in str(error.value)] == [missing]


def test_without_discord_both_ways_are_offered():
    with pytest.raises(ConfigError) as error:
        load_config({**VALID, "DISCORD_WEBHOOK_URL": ""})

    for name in ("DISCORD_BOT_TOKEN", "DISCORD_CHANNEL_ID", "DISCORD_WEBHOOK_URL"):
        assert name in str(error.value)


@pytest.mark.parametrize("webhook", [VALID["DISCORD_WEBHOOK_URL"], "не адреса"])
@pytest.mark.parametrize("extra", ["DISCORD_BOT_TOKEN", "DISCORD_CHANNEL_ID"])
def test_bot_and_webhook_together_are_refused(extra, webhook):
    """Інакше незрозуміло, чим писати, а писати обома це дубль."""
    with pytest.raises(ConfigError) as error:
        load_config({**VALID, "DISCORD_WEBHOOK_URL": webhook, extra: VALID_BOT[extra]})

    # Одне зауваження: що саме заповнено не так, важливо вже після вибору
    [_, problem] = str(error.value).split("\n")
    assert "щось одне" in problem
    assert "secret" not in problem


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
        ("DISCORD_BOT_TOKEN", "discord-secret"),
        ("DISCORD_BOT_TOKEN", "Bot MTIzNDU2.Gabcde.discord-secret"),
        ("DISCORD_CHANNEL_ID", "#стріми"),
        ("DISCORD_CHANNEL_ID", "https://discord.com/channels/123/456"),
    ],
)
def test_wrong_variable_is_named_without_its_value(name, value):
    with pytest.raises(ConfigError) as error:
        load_config({**(VALID if name in VALID else VALID_BOT), name: value})

    assert [other for other in EVERY_NAME if other in str(error.value)] == [name]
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
    printed = repr(load_config(VALID)) + repr(load_config(VALID_BOT))

    for secret in ("telegram-secret", "twitchsecret", "webhook-secret", "discord-secret"):
        assert secret not in printed


def test_example_file_lists_every_variable():
    example = Path(__file__).parent.parent / ".env.example"
    lines = example.read_text(encoding="utf-8").splitlines()
    names = [line.partition("=")[0] for line in lines if line and not line.startswith("#")]

    assert sorted(names) == sorted(EVERY_NAME)
