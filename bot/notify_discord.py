"""Надсилає сповіщення в Discord через вебхук.

Адреса вебхука містить секрет, тому не потрапляє ні в журнал, ні в тексти помилок.
"""

import json
from typing import Any

import httpx

from bot import texts
from bot.delivery import DeliveryUnknown, NoConnection, NotDelivered, TargetGone
from bot.models import LiveStream

_TWITCH_PURPLE = 0x9146FF
_MAX_TITLE = 256


class DiscordNotifier:
    def __init__(self, http: httpx.AsyncClient, webhook_url: str) -> None:
        self._http = http
        # wait=true: Discord відповідає після того, як зберегла повідомлення
        self._url = httpx.URL(webhook_url).copy_merge_params({"wait": "true"})

    async def send(self, stream: LiveStream, preview: bytes | None) -> None:
        payload = _payload(stream, with_preview=preview is not None)
        try:
            if preview is None:
                response = await self._http.post(self._url, json=payload)
            else:
                response = await self._http.post(
                    self._url,
                    data={"payload_json": json.dumps(payload)},
                    files={"files[0]": ("preview.jpg", preview, "image/jpeg")},
                )
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            raise NoConnection("немає зв'язку з Discord") from error
        except httpx.HTTPError as error:
            raise DeliveryUnknown("зв'язок із Discord обірвався") from error

        if response.is_success:
            return
        if response.status_code == 429:
            raise NotDelivered("Discord просить зачекати", _retry_after(response))
        if response.status_code in (401, 404):
            raise TargetGone("вебхук Discord видалено або адреса неправильна")
        if response.status_code == 504:
            raise DeliveryUnknown("Discord не встиг відповісти")
        raise NotDelivered(f"Discord відповів {response.status_code}")


def _payload(stream: LiveStream, *, with_preview: bool) -> dict[str, Any]:
    embed: dict[str, Any] = {
        "author": {"name": texts.on_air(stream.name), "url": stream.url},
        "url": stream.url,
        "description": f"[{texts.WATCH}]({stream.url})",
        "color": _TWITCH_PURPLE,
    }
    if stream.title:
        embed["title"] = stream.title[:_MAX_TITLE]
    if stream.game:
        embed["fields"] = [{"name": texts.GAME, "value": stream.game}]
    if with_preview:
        embed["image"] = {"url": "attachment://preview.jpg"}
    # Порожній parse забороняє будь-які згадки, навіть якщо в назві є @everyone
    return {"embeds": [embed], "allowed_mentions": {"parse": []}}


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.json()["retry_after"])
    except (KeyError, TypeError, ValueError):
        return None
