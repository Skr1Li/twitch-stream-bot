"""Прев'ю: свіжий кадр або чесне «немає», а не сіра заглушка Twitch."""

import httpx
import pytest

from bot.preview import load_preview
from tests.factories import NOW, live, minutes
from tests.fakes import client_for


async def test_preview_is_downloaded_in_full_size(twitch):
    async with client_for(twitch) as http:
        preview = await load_preview(http, live(login="olenka_ua").thumbnail_url, NOW)

    assert preview == "кадр live_user_olenka_ua-1280x720.jpg".encode()


async def test_address_changes_with_time(twitch):
    async with client_for(twitch) as http:
        await load_preview(http, live().thumbnail_url, NOW)
        await load_preview(http, live().thumbnail_url, NOW + minutes(1))

    # 1768068000 це 2026-01-10 18:00:00 UTC
    assert [str(r.url.query, "ascii") for r in twitch.previews_asked()] == [
        "t=1768068000",
        "t=1768068060",
    ]


async def test_twitch_placeholder_is_not_a_preview(twitch):
    twitch.has_previews = False

    # Клієнт, який сам переходить за переадресацією, отримав би заглушку зі статусом 200
    async with client_for(twitch) as http:
        http.follow_redirects = True
        assert await load_preview(http, live().thumbnail_url, NOW) is None


def unreachable(request):
    raise httpx.ConnectTimeout("збій", request=request)


@pytest.mark.parametrize(
    "answer",
    [
        unreachable,
        lambda request: httpx.Response(404, headers={"Content-Type": "image/jpeg"}, content=b"x"),
        lambda request: httpx.Response(200, html="<html></html>"),
        lambda request: httpx.Response(200, headers={"Content-Type": "image/jpeg"}, content=b""),
    ],
    ids=["немає зв'язку", "404", "не картинка", "порожній файл"],
)
async def test_unavailable_preview_is_none(twitch, answer):
    twitch.broken = answer
    async with client_for(twitch) as http:
        assert await load_preview(http, live().thumbnail_url, NOW) is None


@pytest.mark.parametrize("address", ["", "https://[зламана"])
async def test_broken_address_is_none(twitch, address):
    async with client_for(twitch) as http:
        assert await load_preview(http, address, NOW) is None
