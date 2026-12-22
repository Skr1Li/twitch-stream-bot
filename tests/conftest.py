import socket

import pytest
from aiogram import Dispatcher
from aiogram.test import Blueprint, BotTestEnvironment

from bot.db import open_database
from tests.fakes import FakeDiscord, FakeTwitch

CHANNEL_ID = -1001234567890


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Жоден тест не може вийти в мережу."""

    def refuse(*args, **kwargs):
        raise RuntimeError("Тест спробував вийти в мережу")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "bot.db"


@pytest.fixture
def twitch():
    return FakeTwitch()


@pytest.fixture
def discord():
    return FakeDiscord()


@pytest.fixture
async def telegram():
    """Підставний Telegram із каналом, у якому бот адмін."""
    blueprint = Blueprint()
    blueprint.add_channel("Стріми", id=CHANNEL_ID, bot_status="administrator")
    environment = BotTestEnvironment(blueprint=blueprint, dispatcher=Dispatcher())
    yield environment
    await environment.dispose()


@pytest.fixture
def channel(telegram):
    return telegram.chat(CHANNEL_ID)


@pytest.fixture
async def db(db_path):
    async with open_database(db_path) as database:
        yield database
