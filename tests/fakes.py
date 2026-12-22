"""Підставні сервери для тестів. Відповідають тими самими полями, що й справжні."""

from collections.abc import Callable
from urllib.parse import parse_qs

import httpx

from bot.models import LiveStream, Streamer


class FakeTwitch:
    """Відповідає замість Twitch: видає токени й перевіряє запити."""

    def __init__(self) -> None:
        self.streamers: list[Streamer] = []
        self.live: list[LiveStream] = []
        self.requests: list[httpx.Request] = []
        self.tokens_issued = 0
        self.expires_in = 5011271
        # Якщо задано, викликається першою: може повернути збій або підняти виняток
        self.broken: Callable[[httpx.Request], httpx.Response | None] | None = None
        self._valid_token = ""

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._answer))

    def revoke_token(self) -> None:
        self._valid_token = "відкликано"

    def asked(self, path: str) -> list[httpx.Request]:
        return [request for request in self.requests if request.url.path == path]

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.broken is not None and (failure := self.broken(request)) is not None:
            return failure
        if request.url.host == "id.twitch.tv":
            return self._issue_token(request)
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
