"""Клієнт Twitch Helix API: токен застосунку, пошук каналу, стріми в ефірі."""

import logging
import re
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from itertools import batched
from typing import Any

import httpx

from bot.models import LiveStream, Streamer

_log = logging.getLogger(__name__)

_API_URL = "https://api.twitch.tv/helix"
_TOKEN_URL = "https://id.twitch.tv/oauth2/token"

# Більше каналів за один запит Twitch не приймає
_MAX_CHANNELS = 100

# За скільки секунд до кінця строку брати новий токен
_TOKEN_MARGIN = 300

_LOGIN = re.compile(r"[a-z0-9_]{1,25}")
_LINK = re.compile(r"(?:https?://)?(?:www\.|m\.)?twitch\.tv/([^/?#]+)(?:[/?#].*)?")
# Сторінки Twitch, адреса яких схожа на адресу каналу
_NOT_CHANNELS = {"directory", "moderator", "popout", "videos"}


class TwitchError(Exception):
    """Twitch не відповів, відповів помилкою або чимось незрозумілим."""


class TwitchAccessDenied(TwitchError):
    """Twitch не приймає Client ID або Secret: без правильних значень бот не працюватиме."""


def parse_login(text: str) -> str | None:
    """Дістає нік з «нік», «@нік» або посилання на канал. None, якщо це щось інше."""
    text = text.strip().lower()
    link = _LINK.fullmatch(text)
    if link and link[1] in _NOT_CHANNELS:
        return None
    login = link[1] if link else text.removeprefix("@")
    return login if _LOGIN.fullmatch(login) else None


class TwitchClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        client_id: str,
        client_secret: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http
        self._client_id = client_id
        self._client_secret = client_secret
        self._clock = clock
        self._token: str | None = None
        self._token_expires_at = 0.0

    async def get_streams(self, user_ids: Sequence[str]) -> dict[str, LiveStream]:
        """Стріми, які зараз в ефірі, за ID каналу.

        Якщо не вдалася хоч одна частина запиту, піднімає TwitchError: неповна відповідь
        виглядала б так, ніби решта стрімів завершилася.
        """
        found: list[LiveStream | None] = []
        for part in batched(user_ids, _MAX_CHANNELS):
            params = [("first", str(_MAX_CHANNELS)), *(("user_id", user_id) for user_id in part)]
            found += await self._get("/streams", params, _parse_stream)
        streams = {stream.user_id: stream for stream in found if stream is not None}
        if found and not streams:
            raise TwitchError("Twitch прислав лише незрозумілі стріми")
        return streams

    async def get_user(self, login: str) -> Streamer | None:
        """Канал за ніком. None, якщо такого каналу немає."""
        users = await self._get("/users", [("login", login)], _parse_user)
        return users[0] if users else None

    async def _get[T](
        self, path: str, params: Sequence[tuple[str, str]], parse: Callable[[dict[str, Any]], T]
    ) -> list[T]:
        response = await self._request(path, params)
        if response.status_code == 401:
            # Токен відкликали раніше строку: беремо новий і пробуємо ще раз
            self._token = None
            response = await self._request(path, params)
        if response.status_code != 200:
            raise TwitchError(f"Twitch відповів {response.status_code} на {path}")
        try:
            return [parse(item) for item in response.json()["data"]]
        except (KeyError, TypeError, ValueError) as error:
            raise TwitchError(f"Twitch прислав незрозумілу відповідь на {path}") from error

    async def _request(self, path: str, params: Sequence[tuple[str, str]]) -> httpx.Response:
        if self._token is None or self._clock() >= self._token_expires_at:
            await self.renew_token()
        return await self._send(
            "GET",
            _API_URL + path,
            params=params,
            headers={"Authorization": f"Bearer {self._token}", "Client-Id": self._client_id},
        )

    async def renew_token(self) -> None:
        """Бере новий токен застосунку. Перед запитами це відбувається само."""
        response = await self._send(
            "POST",
            _TOKEN_URL,
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "grant_type": "client_credentials",
            },
        )
        if response.status_code in (400, 401, 403):
            raise TwitchAccessDenied("Twitch не прийняв TWITCH_CLIENT_ID або TWITCH_CLIENT_SECRET")
        if response.status_code != 200:
            raise TwitchError(f"Twitch не видав токен: відповідь {response.status_code}")
        try:
            payload = response.json()
            self._token = payload["access_token"]
            self._token_expires_at = self._clock() + payload["expires_in"] - _TOKEN_MARGIN
        except (KeyError, TypeError, ValueError) as error:
            raise TwitchError("Twitch прислав незрозумілу відповідь замість токена") from error

    async def _send(self, method: str, url: str, **options: Any) -> httpx.Response:  # noqa: ANN401
        try:
            return await self._http.request(method, url, **options)
        except httpx.HTTPError as error:
            raise TwitchError(f"Twitch не відповідає ({type(error).__name__})") from error


def _parse_stream(item: dict[str, Any]) -> LiveStream | None:
    """Стрім або None, якщо його не зрозуміти: через один такий не мають мовчати всі."""
    try:
        if not (item["id"] and item["user_id"] and item["user_login"]):
            raise ValueError("немає ID або ніка")
        return LiveStream(
            stream_id=item["id"],
            user_id=item["user_id"],
            login=item["user_login"],
            name=_text(item["user_name"]) or item["user_login"],
            title=_text(item["title"]),
            game=_text(item["game_name"]),
            started_at=datetime.fromisoformat(item["started_at"]),
            thumbnail_url=_text(item["thumbnail_url"]),
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        _log.warning("Пропускаю незрозумілий стрім від Twitch: %r", error)
        return None


def _text(value: str | None) -> str:
    """Текст, який точно можна записати в базу: без null і половинок емодзі."""
    return (value or "").encode("utf-8", "replace").decode()


def _parse_user(item: dict[str, Any]) -> Streamer:
    return Streamer(user_id=item["id"], login=item["login"], name=item["display_name"])
