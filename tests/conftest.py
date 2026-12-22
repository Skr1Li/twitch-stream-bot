import socket
from types import SimpleNamespace

import pytest
from aiogram import Dispatcher
from aiogram.test import Blueprint, BotTestEnvironment

from bot.access import Access
from bot.db import open_database
from bot.handlers import create_dispatcher
from bot.twitch import TwitchClient
from tests.fakes import FakeDiscord, FakeTwitch, client_for
from tests.people import ADMIN_ID, GUEST_ID, MODERATOR_ID, Person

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


@pytest.fixture
async def chats(db, twitch):
    """Підставний Telegram з усіма командами бота. Модератор уже доданий у базу."""
    blueprint = Blueprint()
    users = [
        blueprint.add_user(name, id=user_id)
        for name, user_id in [("Адмін", ADMIN_ID), ("Мод", MODERATOR_ID), ("Гість", GUEST_ID)]
    ]
    for user in users:
        blueprint.add_private_chat(user)
    blueprint.add_supergroup(
        "Група",
        id=CHANNEL_ID,
        members=dict.fromkeys(users, "member"),
        bot_status="administrator",
    )
    await db.add_moderator(MODERATOR_ID)
    async with client_for(twitch) as http:
        dispatcher = create_dispatcher(
            db, TwitchClient(http, "client-id", "client-secret"), Access(db, {ADMIN_ID})
        )
        environment = BotTestEnvironment(blueprint=blueprint, dispatcher=dispatcher)
        yield environment
        await environment.dispose()


@pytest.fixture
def people(chats):
    return SimpleNamespace(
        admin=Person(chats, ADMIN_ID),
        moderator=Person(chats, MODERATOR_ID),
        guest=Person(chats, GUEST_ID),
    )
