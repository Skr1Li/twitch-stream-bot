"""Хто що може. Права визначає лише Telegram ID, однаково для команд і кнопок."""

import pytest
from aiogram.filters import Command

from bot.models import Settings
from tests.conftest import CHANNEL_ID
from tests.factories import OLENKA
from tests.people import ADMIN_ID, GUEST_ID, MODERATOR_ID

EVERYONE = ("admin", "moderator", "guest")
TEAM = ("admin", "moderator")
ADMIN = ("admin",)

# Обидві відмови містять ці слова: «Це може робити лише адмін» і «…лише адмін і модератори»
REFUSAL = "лише адмін"


@pytest.mark.parametrize("who", EVERYONE)
@pytest.mark.parametrize(
    ("command", "allowed"),
    [
        ("/start", EVERYONE),
        ("/add olenka_ua", TEAM),
        ("/remove olenka_ua", TEAM),
        ("/list", TEAM),
        ("/check Граємо до ранку", TEAM),
        ("/filter", ADMIN),
        ("/filter полуниця", ADMIN),
        ("/settings", ADMIN),
        ("/addmod 555", ADMIN),
        ("/delmod 555", ADMIN),
        ("/mods", ADMIN),
    ],
)
async def test_command_answers_only_to_its_roles(people, who, command, allowed):
    reply = await getattr(people, who).send(command)

    assert reply
    assert (REFUSAL not in reply) is (who in allowed)


async def test_refused_commands_change_nothing(people, db, twitch):
    twitch.streamers = [OLENKA]
    await people.guest.send("/add olenka_ua")
    assert await db.list_streamers() == []

    await db.add_streamer(OLENKA)
    await people.guest.send("/remove olenka_ua")
    assert await db.list_streamers() == [OLENKA]

    for person in (people.guest, people.moderator):
        await person.send("/filter полуниця")
        await person.send("/addmod 555")
        await person.send(f"/delmod {MODERATOR_ID}")
    assert await db.list_moderators() == [MODERATOR_ID]
    assert await db.get_settings() == Settings()


async def test_moderator_gains_and_loses_rights_at_once(people):
    assert REFUSAL in await people.guest.send("/list")
    await people.admin.send(f"/addmod {GUEST_ID}")
    assert REFUSAL not in await people.guest.send("/list")
    await people.admin.send(f"/delmod {GUEST_ID}")
    assert REFUSAL in await people.guest.send("/list")


@pytest.mark.parametrize("who", ["moderator", "guest"])
async def test_button_is_refused_to_everyone_but_admin(people, chats, db, who):
    """Кнопка могла лишитися в людини, яка вже не адмін."""
    person = getattr(people, who)
    await people.admin.send("/settings")
    keyboard = people.admin.last_message().reply_markup
    user_id = {"moderator": MODERATOR_ID, "guest": GUEST_ID}[who]
    old = await chats.bot.send_message(user_id, "Налаштування", reply_markup=keyboard)

    answer = await person.click("Discord", message=old)

    assert REFUSAL in answer
    assert await db.get_settings() == Settings()


async def test_new_command_without_role_is_closed(people, chats):
    """Якщо в новій команді забули вказати роль, вона доступна лише адміну."""

    async def forgotten(message):
        await message.answer("таємниця")

    chats.dispatcher.message.register(forgotten, Command("forgotten"))

    assert REFUSAL in await people.guest.send("/forgotten")
    assert REFUSAL in await people.moderator.send("/forgotten")
    assert await people.admin.send("/forgotten") == "таємниця"


@pytest.mark.parametrize("command", ["/start", "/list", "/settings", "/add"])
@pytest.mark.parametrize("user_id", [ADMIN_ID, GUEST_ID])
async def test_bot_is_silent_in_groups(chats, command, user_id):
    await chats.user(user_id).in_(CHANNEL_ID).send(command)

    assert [message.text for message in chats.chat(CHANNEL_ID).messages] == [command]
