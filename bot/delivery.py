"""Чим може закінчитися надсилання. Від цього залежить, чи пробувати ще раз."""

from typing import Protocol

from bot.models import LiveStream


class Notifier(Protocol):
    async def send(self, stream: LiveStream, preview: bytes | None) -> None:
        """Надсилає сповіщення. Якщо не вийшло, піднімає один із винятків нижче."""


class NotDelivered(Exception):
    """Сповіщення точно не надіслано, тож його можна надіслати пізніше."""

    def __init__(self, reason: str, retry_after: float | None = None) -> None:
        super().__init__(reason)
        # Скільки секунд сервіс просить зачекати, якщо просить
        self.retry_after = retry_after


class NoConnection(NotDelivered):
    """З'єднатися не вдалося, тож надсилання навіть не почалося."""


class TargetGone(NotDelivered):
    """Адреси більше немає: повторювати марно, доки людина не виправить налаштування."""


class DeliveryUnknown(Exception):
    """Зв'язок обірвався посеред надсилання, тож сповіщення могло дійти.

    Повторювати не можна: вийшов би дубль.
    """
