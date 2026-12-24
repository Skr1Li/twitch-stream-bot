"""Підставні сервери для тестів. Відповідають тими самими полями, що й справжні."""

import email
import json
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qs

import httpx

from bot.models import LiveStream, Streamer

WEBHOOK_PATH = "/api/webhooks/123456789012345678/webhook-secret"
WEBHOOK_URL = f"https://discord.com{WEBHOOK_PATH}"

DISCORD_BOT_TOKEN = "MTIzNDU2.Gabcde.discord-secret"
DISCORD_CHANNEL_ID = 1234567890123456789
BOT_PATH = f"/api/v10/channels/{DISCORD_CHANNEL_ID}/messages"


def client_for(*servers) -> httpx.AsyncClient:
    """HTTP-клієнт, для якого існують лише ці сервери."""
    by_host = {host: server for server in servers for host in server.hosts}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host not in by_host:
            raise httpx.ConnectError("Такого сервера немає", request=request)
        return by_host[request.url.host].answer(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(answer))


class FakeTwitch:
    """Відповідає замість Twitch: видає токени, перевіряє запити й роздає прев'ю."""

    hosts = ("id.twitch.tv", "api.twitch.tv", "static-cdn.jtvnw.net")

    def __init__(self) -> None:
        self.streamers: list[Streamer] = []
        self.live: list[LiveStream] = []
        self.requests: list[httpx.Request] = []
        self.tokens_issued = 0
        self.has_previews = True
        self.expires_in = 5011271
        # Якщо задано, викликається першою: може повернути збій або підняти виняток
        self.broken: Callable[[httpx.Request], httpx.Response | None] | None = None
        self._valid_token = ""

    def revoke_token(self) -> None:
        self._valid_token = "відкликано"

    def asked(self, path: str) -> list[httpx.Request]:
        return [request for request in self.requests if request.url.path == path]

    def previews_asked(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.host == "static-cdn.jtvnw.net"]

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.broken is not None and (failure := self.broken(request)) is not None:
            return failure
        if request.url.host == "id.twitch.tv":
            return self._issue_token(request)
        if request.url.host == "static-cdn.jtvnw.net":
            return self._preview(request)
        if (
            request.headers.get("Authorization") != f"Bearer {self._valid_token}"
            or request.headers.get("Client-Id") != "client-id"
        ):
            return _twitch_error(401, "Unauthorized", "Invalid OAuth token")
        return {"/helix/streams": self._streams, "/helix/users": self._users}[request.url.path](
            request
        )

    def _issue_token(self, request: httpx.Request) -> httpx.Response:
        form = parse_qs(request.content.decode())
        if form != {
            "client_id": ["client-id"],
            "client_secret": ["client-secret"],
            "grant_type": ["client_credentials"],
        }:
            return httpx.Response(403, json={"status": 403, "message": "invalid client secret"})
        self.tokens_issued += 1
        self._valid_token = f"token-{self.tokens_issued}"
        return httpx.Response(
            200,
            json={
                "access_token": self._valid_token,
                "expires_in": self.expires_in,
                "token_type": "bearer",
            },
        )

    def _preview(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[1]
        if not self.has_previews and name.startswith("live_user_"):
            # Так справжній CDN відповідає про канал без кадру: сама заглушка існує
            placeholder = "https://static-cdn.jtvnw.net/ttv-static/404_preview-1280x720.jpg"
            return httpx.Response(302, headers={"Location": placeholder}, html="<html></html>")
        return httpx.Response(
            200, content=f"кадр {name}".encode(), headers={"Content-Type": "image/jpeg"}
        )

    def _streams(self, request: httpx.Request) -> httpx.Response:
        wanted = request.url.params.get_list("user_id")
        if len(wanted) > 100:
            return _twitch_error(400, "Bad Request", "The maximum number of user IDs is 100")
        # Без user_id справжній Twitch віддає найпопулярніші стріми всього сайту
        found = [s for s in self.live if s.user_id in wanted] if wanted else self.live
        return httpx.Response(
            200, json={"data": [_stream_json(stream) for stream in found], "pagination": {}}
        )

    def _users(self, request: httpx.Request) -> httpx.Response:
        wanted = request.url.params.get_list("login")
        found = [_user_json(s) for s in self.streamers if s.login in wanted]
        return httpx.Response(200, json={"data": found})


@dataclass
class DiscordMessage:
    payload: dict
    files: dict[str, bytes]

    @property
    def embed(self) -> dict:
        [embed] = self.payload["embeds"]
        return embed


class FakeDiscord:
    """Приймає повідомлення вебхука й бота, відхиляє ті, які відхилив би Discord."""

    hosts = ("discord.com",)

    def __init__(self) -> None:
        self.messages: list[DiscordMessage] = []
        self.requests: list[httpx.Request] = []
        # Якщо задано, викликається першою: може повернути збій або підняти виняток
        self.broken: Callable[[httpx.Request], httpx.Response | None] | None = None

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.broken is not None and (failure := self.broken(request)) is not None:
            return failure
        by_bot = "/channels/" in request.url.path
        if by_bot and request.headers.get("Authorization") != f"Bot {DISCORD_BOT_TOKEN}":
            return httpx.Response(401, json={"message": "401: Unauthorized", "code": 0})
        if request.method != "POST" or request.url.path not in (WEBHOOK_PATH, BOT_PATH):
            unknown = ("Unknown Channel", 10003) if by_bot else ("Unknown Webhook", 10015)
            return httpx.Response(404, json=dict(zip(("message", "code"), unknown, strict=True)))
        message = _read_discord(request)
        if problem := _embed_problem(message) or _button_problem(message):
            return httpx.Response(400, json={"message": problem, "code": 50035})
        self.messages.append(message)
        if not by_bot and request.url.params.get("wait") != "true":
            return httpx.Response(204)
        return httpx.Response(
            200, json={"id": str(len(self.messages)), "type": 0, **message.payload}
        )


def _read_discord(request: httpx.Request) -> DiscordMessage:
    content_type = request.headers["Content-Type"]
    if content_type == "application/json":
        return DiscordMessage(json.loads(request.content), {})
    form = email.message_from_bytes(
        f"Content-Type: {content_type}\r\n\r\n".encode() + request.content
    )
    payload, files = {}, {}
    for part in form.get_payload():
        if part.get_param("name", header="Content-Disposition") == "payload_json":
            payload = json.loads(part.get_payload(decode=True))
        else:
            files[part.get_filename()] = part.get_payload(decode=True)
    return DiscordMessage(payload, files)


def _embed_problem(message: DiscordMessage) -> str | None:
    """Обмеження з документації Discord, через які вона повертає 400."""
    embed = message.embed
    texts = {
        "title": (embed.get("title"), 256),
        "description": (embed.get("description"), 4096),
        "author.name": (embed.get("author", {}).get("name"), 256),
    }
    for field in embed.get("fields", []):
        texts[f"field {field['name']}"] = (field["value"], 1024)
    for name, (text, limit) in texts.items():
        if text is not None and not 1 <= len(text) <= limit:
            return f"{name}: Must be between 1 and {limit} in length."
    image = embed.get("image", {}).get("url", "")
    if (
        image.startswith("attachment://")
        and image.removeprefix("attachment://") not in message.files
    ):
        return "image: referenced attachment not found"
    return None


def _button_problem(message: DiscordMessage) -> str | None:
    """Вимоги до кнопки-посилання: вона лежить у рядку, має адресу й не має custom_id."""
    for row in message.payload.get("components", []):
        if row["type"] != 1:
            return "components: buttons must be inside an action row"
        for button in row["components"]:
            if (button["type"], button["style"]) != (2, 5) or "custom_id" in button:
                return "components: not a link button"
            if not 1 <= len(button["label"]) <= 80 or not 1 <= len(button["url"]) <= 512:
                return "components: wrong length of label or url"
    return None


def _twitch_error(status: int, error: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": error, "status": status, "message": message})


def _stream_json(stream: LiveStream) -> dict:
    return {
        "id": stream.stream_id,
        "user_id": stream.user_id,
        "user_login": stream.login,
        "user_name": stream.name,
        "game_id": "27471" if stream.game else "",
        "game_name": stream.game,
        "type": "live",
        "title": stream.title,
        "tags": ["Українська"],
        "viewer_count": 42,
        "started_at": stream.started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "language": "uk",
        "thumbnail_url": stream.thumbnail_url,
        "tag_ids": [],
        "is_mature": False,
    }


def _user_json(streamer: Streamer) -> dict:
    return {
        "id": streamer.user_id,
        "login": streamer.login,
        "display_name": streamer.name,
        "type": "",
        "broadcaster_type": "",
        "description": "",
        "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/x-300x300.png",
        "offline_image_url": "",
        "view_count": 0,
        "created_at": "2020-01-01T00:00:00Z",
    }
