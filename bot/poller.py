"""Цикл перевірки: раз на 60 секунд питає Twitch і надсилає сповіщення про нові стріми."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from datetime import UTC, datetime, timedelta

import httpx

from bot.db import Database
from bot.delivery import DeliveryUnknown, NoConnection, NotDelivered, Notifier, TargetGone
from bot.models import LiveStream, Target
from bot.preview import load_preview
from bot.tracker import track_streams, wanted_targets
from bot.twitch import TwitchClient, TwitchError

_log = logging.getLogger(__name__)

_INTERVAL = 60
# Пауза, яка минає до наступної перевірки, але діє до кінця цієї
_UNTIL_NEXT_CHECK = 1


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    with suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), seconds)


class Poller:
    def __init__(
        self,
        db: Database,
        twitch: TwitchClient,
        http: httpx.AsyncClient,
        notifiers: Mapping[Target, Notifier],
    ) -> None:
        self._db = db
        self._twitch = twitch
        self._http = http
        self._notifiers = notifiers
        # Куди й доки не надсилати, бо сервіс просив зачекати або не відповідає
        self._paused_until: dict[Target, datetime] = {}
        # Куди не надсилати до перезапуску, бо адреси вже немає
        self._gone: set[Target] = set()

    async def run(
        self,
        stop: asyncio.Event,
        *,
        clock: Callable[[], float] = time.monotonic,
        wait: Callable[[asyncio.Event, float], Awaitable[None]] = _wait,
    ) -> None:
        """Перевіряє раз на 60 секунд. Після stop закінчує почату перевірку й виходить."""
        while not stop.is_set():
            next_check = clock() + _INTERVAL
            try:
                await self.check(datetime.now(UTC))
            except Exception:
                _log.exception("Перевірка зламалася, наступна буде за розкладом")
            await wait(stop, max(0, next_check - clock()))

    async def check(self, now: datetime) -> None:
        """Одна перевірка всіх стрімерів."""
        streamers = await self._db.list_streamers()
        try:
            live = await self._twitch.get_streams([streamer.user_id for streamer in streamers])
        except TwitchError as error:
            _log.warning("Перевірку пропущено: %s", error)
            return
        for broadcast_id, stream in await track_streams(self._db, streamers, live, now):
            try:
                await self._announce(broadcast_id, stream, now)
            except Exception:
                _log.exception("%s: сповіщення зламалося, решта стрімів іде далі", stream.login)

    async def _announce(self, broadcast_id: int, stream: LiveStream, now: datetime) -> None:
        """Надсилає сповіщення туди, куди треба й де його ще не було."""
        wanted = wanted_targets(stream.title, await self._db.get_settings())
        already = await self._db.notified_targets(broadcast_id)
        targets = [t for t in wanted if t not in already and self._is_open(t, now)]
        if not targets:
            return
        preview = await load_preview(self._http, stream.thumbnail_url, now)
        for target in targets:
            # Запис з'являється до надсилання: якщо бота вимкнуть посередині, дубля не буде
            if await self._db.claim_notification(broadcast_id, target):
                await self._send(target, broadcast_id, stream, preview, now)

    async def _send(
        self,
        target: Target,
        broadcast_id: int,
        stream: LiveStream,
        preview: bytes | None,
        now: datetime,
    ) -> None:
        about = f"{stream.login} ({target})"
        try:
            await self._notifiers[target].send(stream, preview)
        except NotDelivered as error:
            await self._db.release_notification(broadcast_id, target)
            if isinstance(error, TargetGone):
                self._gone.add(target)
                _log.error("%s: %s. До перезапуску сюди не надсилаю", about, error)
                return
            if isinstance(error, NoConnection):
                self._pause(target, now, _UNTIL_NEXT_CHECK)
            elif error.retry_after is not None:
                self._pause(target, now, error.retry_after)
            _log.warning("%s: не надіслано, %s. Спробую ще раз", about, error)
        except DeliveryUnknown as error:
            # Якщо сервіс завис, про інші стріми краще написати пізніше, ніж загубити й їх
            self._pause(target, now, _UNTIL_NEXT_CHECK)
            _log.warning("%s: невідомо, чи дійшло, %s. Не повторюю", about, error)
        except Exception:
            _log.exception("%s: невідомо, чи дійшло, несподівана помилка. Не повторюю", about)
        else:
            _log.info("%s: сповіщення надіслано", about)

    def _pause(self, target: Target, now: datetime, seconds: float) -> None:
        self._paused_until[target] = now + timedelta(seconds=seconds)

    def _is_open(self, target: Target, now: datetime) -> bool:
        paused_until = self._paused_until.get(target)
        return target not in self._gone and (paused_until is None or paused_until <= now)
