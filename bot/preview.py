"""Завантажує прев'ю стріму."""

from datetime import datetime

import httpx

_WIDTH, _HEIGHT = 1280, 720


async def load_preview(http: httpx.AsyncClient, thumbnail_url: str, now: datetime) -> bytes | None:
    """Свіжий кадр стріму або None, якщо його немає."""
    url = thumbnail_url.replace("{width}", str(_WIDTH)).replace("{height}", str(_HEIGHT))
    try:
        # Коли кадру ще немає, Twitch переадресовує на сіру заглушку, тож туди не йдемо.
        # Мітка часу потрібна, щоб не отримати стару картинку з кешу
        response = await http.get(
            url, params={"t": str(int(now.timestamp()))}, follow_redirects=False
        )
    except (httpx.HTTPError, httpx.InvalidURL):
        return None
    is_image = response.headers.get("Content-Type", "").startswith("image/")
    if response.status_code != 200 or not is_image:
        return None
    return response.content or None
