"""Надсилає сповіщення в Discord: від імені бота або через вебхук.

Токен бота й адреса вебхука секретні, тому не потрапляють ні в журнал, ні в тексти помилок.
"""

import json
from collections.abc import Mapping
from typing import Any, ClassVar

import httpx

from bot import texts
from bot.delivery import DeliveryUnknown, NoConnection, NotDelivered, TargetGone
from bot.models import LiveStream

_API_URL = "https://discord.com/api/v10"
# Discord вимагає такого вигляду, інакше може блокувати запити
_USER_AGENT = f"DiscordBot (https://www.python-httpx.org, {httpx.__version__})"

_TWITCH_PURPLE = 0x9146FF
_MAX_TITLE = 256

# Типи й вигляд компонентів у повідомленні Discord
_ROW, _BUTTON, _LINK_STYLE = 1, 2, 5


class _DiscordNotifier:
    """Спільне для бота й вебхука: надсилає повідомлення й розрізняє збої."""

    # Відповіді, після яких пробувати марно, доки людина не змінить .env
    _gone: ClassVar[Mapping[int, str]]
    # Відмови, причину яких можна пояснити. Пробувати далі варто
    _refusals: ClassVar[Mapping[int, str]] = {}

    def __init__(
        self, http: httpx.AsyncClient, url: httpx.URL, headers: Mapping[str, str] | None = None
    ) -> None:
        self._http = http
        self._url = url
        self._headers = {"User-Agent": _USER_AGENT, **(headers or {})}

    async def send(self, stream: LiveStream, preview: bytes | None) -> None:
        payload = self._payload(stream, _embed(stream, with_preview=preview is not None))
        try:
            if preview is None:
                response = await self._http.post(self._url, json=payload, headers=self._headers)
            else:
                response = await self._http.post(
                    self._url,
                    data={"payload_json": json.dumps(payload)},
                    files={"files[0]": ("preview.jpg", preview, "image/jpeg")},
                    headers=self._headers,
                )
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            raise NoConnection("немає зв'язку з Discord") from error
        except httpx.HTTPError as error:
            raise DeliveryUnknown("зв'язок із Discord обірвався") from error

        status = response.status_code
        if response.is_success:
            return
        if status == 429:
            raise NotDelivered("Discord просить зачекати", _retry_after(response))
        if status in self._gone:
            raise TargetGone(self._gone[status])
        if status == 504:
            raise DeliveryUnknown("Discord не встиг відповісти")
        raise NotDelivered(self._refusals.get(status, f"Discord відповів {status}"))

    def _payload(self, stream: LiveStream, embed: dict[str, Any]) -> dict[str, Any]:
        # Порожній parse забороняє будь-які згадки, навіть якщо в назві є @everyone
        return {"embeds": [embed], "allowed_mentions": {"parse": []}}


class DiscordBotNotifier(_DiscordNotifier):
    """Пише в канал від імені бота. Постійного з'єднання з Discord для цього не треба."""

    _gone: ClassVar = {
        401: "Discord не прийняв DISCORD_BOT_TOKEN",
        404: "у Discord немає каналу DISCORD_CHANNEL_ID",
    }
    _refusals: ClassVar = {403: "бот Discord не має доступу до каналу або права писати в ньому"}

    def __init__(self, http: httpx.AsyncClient, token: str, channel_id: int) -> None:
        super().__init__(
            http,
            httpx.URL(f"{_API_URL}/channels/{channel_id}/messages"),
            {"Authorization": f"Bot {token}"},
        )

    def _payload(self, stream: LiveStream, embed: dict[str, Any]) -> dict[str, Any]:
        button = {"type": _BUTTON, "style": _LINK_STYLE, "label": texts.WATCH, "url": stream.url}
        row = {"type": _ROW, "components": [button]}
        return {**super()._payload(stream, embed), "components": [row]}


class DiscordWebhookNotifier(_DiscordNotifier):
    """Пише через вебхук. Кнопок там немає, тому замість кнопки посилання."""

    _gone: ClassVar = dict.fromkeys((401, 404), "вебхук Discord видалено або адреса неправильна")

    def __init__(self, http: httpx.AsyncClient, webhook_url: str) -> None:
        # wait=true: Discord відповідає після того, як зберегла повідомлення
        super().__init__(http, httpx.URL(webhook_url).copy_merge_params({"wait": "true"}))

    def _payload(self, stream: LiveStream, embed: dict[str, Any]) -> dict[str, Any]:
        link = {"description": f"[{texts.WATCH}]({stream.url})"}
        return super()._payload(stream, {**embed, **link})


def _embed(stream: LiveStream, *, with_preview: bool) -> dict[str, Any]:
    embed: dict[str, Any] = {
        "author": {"name": texts.on_air(stream.name), "url": stream.url},
        "url": stream.url,
        "color": _TWITCH_PURPLE,
    }
    if stream.title:
        embed["title"] = stream.title[:_MAX_TITLE]
    if stream.game:
        embed["fields"] = [{"name": texts.GAME, "value": stream.game}]
    if with_preview:
        embed["image"] = {"url": "attachment://preview.jpg"}
    return embed


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.json()["retry_after"])
    except (KeyError, TypeError, ValueError):
        return None
