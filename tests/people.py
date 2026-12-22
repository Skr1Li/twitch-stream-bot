"""Люди, які пишуть боту. Тести бачать те саме, що бачили б вони в Telegram."""

from aiogram.methods import AnswerCallbackQuery

ADMIN_ID = 111
MODERATOR_ID = 222
GUEST_ID = 333


class Person:
    def __init__(self, environment, user_id: int) -> None:
        self._environment = environment
        self._actor = environment.user(user_id)
        self._chat = environment.chat(user_id)

    async def send(self, text: str) -> str:
        """Пише боту й повертає його відповідь. Порожній рядок, якщо бот промовчав."""
        seen = len(self._chat.messages)
        await self._actor.send(text)
        _own, *replies = self._chat.messages[seen:]
        return "\n---\n".join(reply.text for reply in replies)

    def buttons(self) -> list[str]:
        """Написи на кнопках останнього повідомлення."""
        return [button.text for button in self._keyboard()]

    async def click(self, label: str, message=None) -> str:
        """Натискає кнопку, у написі якої є label, і повертає спливну відповідь."""
        [button] = [button for button in self._keyboard(message) if label in button.text]
        await self._actor.click(button, message=message)
        return self._environment.calls.last(AnswerCallbackQuery).text

    def last_message(self):
        return self._chat.messages[-1]

    def _keyboard(self, message=None):
        message = message or self._chat.messages[-1]
        return [button for row in message.reply_markup.inline_keyboard for button in row]
