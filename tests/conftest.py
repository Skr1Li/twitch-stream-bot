import socket

import pytest

from bot.db import open_database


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
async def db(db_path):
    async with open_database(db_path) as database:
        yield database
