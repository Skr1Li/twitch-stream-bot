"""Команди: що бот відповідає і що змінює."""

import httpx
import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageReplyMarkup, SendMessage

from bot.models import Setting, Settings, Streamer
from tests.factories import OLENKA, TARAS, live
from tests.people import ADMIN_ID, GUEST_ID, MODERATOR_ID

WORDS = ("вишня", "полуниця")


@pytest.fixture
def admin(people):
    return people.admin


# /start


@pytest.mark.parametrize(
    ("who", "user_id", "role"),
    [
        ("admin", ADMIN_ID, "адмін"),
        ("moderator", MODERATOR_ID, "модератор"),
        ("guest", GUEST_ID, "гість"),
    ],
)
async def test_start_shows_id_and_role(people, who, user_id, role):
    reply = await getattr(people, who).send("/start")

    assert f"Ваш Telegram ID: {user_id}\nРоль: {role}" in reply
    assert ("надішліть цей ID адміну" in reply) is (who == "guest")


# /add


@pytest.mark.parametrize(
    "command", ["/add olenka_ua", "/add https://www.twitch.tv/Olenka_UA", "/Add @olenka_ua"]
)
async def test_add_saves_existing_channel(admin, db, twitch, command):
    twitch.streamers = [OLENKA, TARAS]

    assert "Додано: Olenka" in await admin.send(command)
    assert await db.list_streamers() == [OLENKA]


async def test_add_refuses_missing_channel(admin, db, twitch):
    reply = await admin.send("/add nema_takoho")

    assert "nema_takoho" in reply
    assert "немає" in reply
    assert "/add olenka_ua" in reply
    assert await db.list_streamers() == []


async def test_add_twice_says_already_added(admin, db, twitch):
    twitch.streamers = [OLENKA]
    await admin.send("/add olenka_ua")
    reply = await admin.send("/add olenka_ua")

    assert "уже є в списку" in reply
    assert "/remove olenka_ua" in reply
    assert await db.list_streamers() == [OLENKA]


async def test_add_learns_new_nick_of_known_streamer(admin, db, twitch):
    await db.add_streamer(OLENKA)
    renamed = Streamer(user_id="101", login="olenka_live", name="OlenkaLive")
    twitch.streamers = [renamed]

    assert "/remove olenka_live" in await admin.send("/add olenka_live")
    assert await db.list_streamers() == [renamed]


@pytest.mark.parametrize("args", ["", " https://youtube.com/olenka", " два слова"])
async def test_add_without_channel_shows_example(admin, db, twitch, args):
    assert "/add olenka_ua" in await admin.send(f"/add{args}")
    assert twitch.requests == []


async def test_add_when_twitch_is_down_adds_nobody(admin, db, twitch):
    twitch.streamers = [OLENKA]
    twitch.broken = lambda request: httpx.Response(503)
    reply = await admin.send("/add olenka_ua")

    assert "Twitch зараз не відповідає" in reply
    assert "немає" not in reply  # про сам канал нічого не відомо
    assert await db.list_streamers() == []


# /remove


@pytest.mark.parametrize("command", ["/remove olenka_ua", "/remove twitch.tv/Olenka_UA"])
async def test_remove_deletes_streamer(admin, db, command):
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)

    assert "Прибрано: Olenka" in await admin.send(command)
    assert await db.list_streamers() == [TARAS]


async def test_remove_names_everyone_with_this_nick(admin, db):
    """Один канал змінив нік, поки не був в ефірі, а його старий нік зайняв інший."""
    await db.add_streamer(OLENKA)
    await db.add_streamer(Streamer(user_id="103", login="olenka_ua", name="Нова Оленка"))

    reply = await admin.send("/remove olenka_ua")

    assert "Olenka" in reply
    assert "Нова Оленка" in reply
    assert await db.list_streamers() == []


async def test_remove_unknown_says_not_in_list(admin, db):
    await db.add_streamer(TARAS)
    reply = await admin.send("/remove olenka_ua")

    assert "olenka_ua" in reply
    assert "немає в списку" in reply
    assert "/list" in reply
    assert await db.list_streamers() == [TARAS]


@pytest.mark.parametrize("args", ["", " https://youtube.com/olenka"])
async def test_remove_without_nick_shows_example(admin, args):
    assert "/remove olenka_ua" in await admin.send(f"/remove{args}")


# /list


async def test_list_shows_live_first_then_the_rest(admin, db, twitch):
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)
    twitch.live = [live(TARAS, title="Граємо на Полуниці")]

    assert await admin.send("/list") == (
        "🔴 В ефірі: 1\nTaras: Граємо на Полуниці\n\nНе в ефірі: 1\nOlenka (olenka_ua)"
    )


async def test_list_links_to_live_stream(admin, db, twitch):
    await db.add_streamer(TARAS)
    twitch.live = [live(TARAS)]
    await admin.send("/list")

    [link] = admin.last_message().entities
    assert link.url == "https://www.twitch.tv/taras"


async def test_list_when_nobody_is_live(admin, db):
    await db.add_streamer(TARAS)

    assert await admin.send("/list") == "Зараз ніхто не в ефірі\n\nНе в ефірі: 1\nTaras"


async def test_list_when_everybody_is_live(admin, db, twitch):
    await db.add_streamer(TARAS)
    twitch.live = [live(TARAS, title="Граємо")]

    assert await admin.send("/list") == "🔴 В ефірі: 1\nTaras: Граємо"


async def test_list_shows_stream_without_title(admin, db, twitch):
    await db.add_streamer(TARAS)
    twitch.live = [live(TARAS, title="")]

    assert await admin.send("/list") == "🔴 В ефірі: 1\nTaras"


async def test_empty_list_shows_how_to_add(admin):
    reply = await admin.send("/list")

    assert "Список порожній" in reply
    assert "/add olenka_ua" in reply


async def test_list_when_twitch_is_down_does_not_say_offline(admin, db, twitch):
    await db.add_streamer(TARAS)
    twitch.broken = lambda request: httpx.Response(503)
    reply = await admin.send("/list")

    assert "Twitch зараз не відповідає" in reply
    assert "Не в ефірі" not in reply
    assert "Taras" in reply


async def test_long_list_is_split_into_messages(admin, chats, db, twitch):
    streamers = [
        Streamer(str(n), f"streamer_number_{n}", f"Streamer_Number_{n}") for n in range(150)
    ]
    for streamer in streamers:
        await db.add_streamer(streamer)
    twitch.live = [live(streamer, title="Граємо " * 20) for streamer in streamers]

    reply = await admin.send("/list")

    assert all(streamer.name in reply for streamer in streamers)
    # Telegram рахує довжину без розмітки, тож із розміткою запас лише більший
    assert all(len(call.text) <= 4096 for call in chats.calls.all(SendMessage))


# /check


async def test_check_says_whether_title_passes(admin, db):
    await db.set_filter_words(WORDS)

    assert "✅ Назва пройде" in await admin.send("/check Граємо на P0lun1tsa")
    assert "✅ Назва пройде" in await admin.send("/check Цвіте вишня")
    assert "❌ Назва не пройде" in await admin.send("/check Полуничний пиріг")


async def test_check_reminds_that_filter_is_off(admin, db):
    await db.set_filter_words(WORDS)
    assert "вимкнено" not in await admin.send("/check Полуничний пиріг")

    await db.set_setting(Setting.WORD_FILTER, False)
    for title, answer in (("Полуничний пиріг", "❌ Назва не"), ("Цвіте вишня", "✅ Назва")):
        reply = await admin.send(f"/check {title}")
        assert f"{answer} пройде" in reply
        assert "вимкнено" in reply


async def test_check_before_word_is_set(admin):
    reply = await admin.send("/check Полуничний пиріг")

    assert "про всі стріми" in reply
    assert "/filter" in reply
    assert "пройде" not in reply


async def test_check_without_title_shows_example(admin):
    assert "/check Граємо до ранку" in await admin.send("/check")


async def test_check_reads_long_title_to_the_end(admin, db):
    await db.set_filter_words(WORDS)

    assert "✅ Назва пройде" in await admin.send("/check " + "а" * 4000 + " Полуниця")


# /filter


async def test_filter_replaces_words_and_turns_filter_on(admin, db):
    await db.set_filter_words(("суниця",))
    await db.set_setting(Setting.WORD_FILTER, False)
    reply = await admin.send("/filter вишня, темний ліс")

    assert "«вишня»\nабо «темний ліс»" in reply
    assert (await db.get_settings()).active_words == ("вишня", "темний ліс")


async def test_filter_without_words_shows_what_is_set(admin, db):
    reply = await admin.send("/filter")
    assert "про всі стріми" in reply
    assert "/filter полуниця" in reply

    await db.set_filter_words(WORDS)
    reply = await admin.send("/filter")
    assert "«вишня»\nабо «полуниця»" in reply
    assert "/filter полуниця" in reply
    assert "вимкнено" not in reply

    await db.set_setting(Setting.WORD_FILTER, False)
    reply = await admin.send("/filter")
    assert "«вишня»\nабо «полуниця»" in reply
    assert "вимкнено" in reply


@pytest.mark.parametrize("args", ["🍓", ", ,", "!!!"])
async def test_filter_needs_letters_or_digits(admin, db, args):
    await db.set_filter_words(WORDS)
    reply = await admin.send(f"/filter {args}")

    assert "літер" in reply
    assert "/filter полуниця" in reply
    assert (await db.get_settings()).filter_words == WORDS


async def test_too_long_filter_is_refused(admin, db):
    """Вираз із тисяч символів будується секундами, і весь цей час бот не відповідає."""
    await db.set_filter_words(WORDS)

    assert "1000" in await admin.send("/filter " + "а" * 1001)
    assert (await db.get_settings()).filter_words == WORDS

    assert "Готово" in await admin.send("/filter " + "а" * 1000)


async def test_many_words_are_split_into_messages(admin, chats, db):
    words = [f"слово{number}" for number in range(400)]
    await db.set_filter_words(words)
    for command in ("/filter", "/settings"):
        reply = await admin.send(command)
        assert all(f"«{word}»" in reply for word in words)

    assert all(len(call.text) <= 4096 for call in chats.calls.all(SendMessage))


@pytest.mark.parametrize("command", ["/check", "/add", "/remove", "/filter"])
async def test_answer_to_very_long_text_fits_into_message(admin, chats, command):
    await admin.send(f"{command} " + "а" * (4096 - len(command) - 1))

    assert len(chats.calls.last(SendMessage).text) <= 4096


# Чужий текст показується як є


async def test_text_from_people_and_twitch_is_not_markup(admin, db, twitch):
    nasty = "<b>&amp; <3"
    assert nasty in await admin.send(f"/check {nasty}")
    assert nasty in await admin.send(f"/add {nasty}")
    assert nasty in await admin.send(f"/remove {nasty}")
    for command in (f"/filter {nasty}", "/filter", "/settings"):
        assert nasty in await admin.send(command)

    twitch.streamers = [Streamer("7", "nasty", nasty)]
    assert nasty in await admin.send("/add nasty")
    twitch.live = [live(twitch.streamers[0], title=nasty)]
    assert (await admin.send("/list")).count(nasty) == 2
    assert nasty in await admin.send("/remove nasty")


# /settings


async def test_settings_show_current_state(admin, db):
    await db.set_filter_words(WORDS)
    await db.set_setting(Setting.DISCORD, False)
    reply = await admin.send("/settings")

    assert admin.buttons() == ["✅ Telegram", "❌ Discord", "✅ Фільтр за словом"]
    assert "«вишня»\nабо «полуниця»" in reply


async def test_filter_cannot_be_turned_on_before_word_is_set(admin, db):
    assert "/filter полуниця" in await admin.send("/settings")
    assert admin.buttons() == ["✅ Telegram", "✅ Discord", "❌ Фільтр за словом"]

    assert "/filter полуниця" in await admin.click("Фільтр")
    assert admin.buttons() == ["✅ Telegram", "✅ Discord", "❌ Фільтр за словом"]
    assert await db.get_settings() == Settings()


@pytest.mark.parametrize(
    ("label", "changed"),
    [
        ("Telegram", Settings(telegram=False, filter_words=WORDS)),
        ("Discord", Settings(discord=False, filter_words=WORDS)),
        ("Фільтр", Settings(word_filter=False, filter_words=WORDS)),
    ],
)
async def test_button_turns_setting_off_and_on(admin, db, label, changed):
    await db.set_filter_words(WORDS)
    await admin.send("/settings")

    assert "вимкнено" in await admin.click(label)
    assert await db.get_settings() == changed
    assert [label in button for button in admin.buttons() if button.startswith("❌")] == [True]

    assert "увімкнено" in await admin.click(label)
    assert await db.get_settings() == Settings(filter_words=WORDS)
    assert not [button for button in admin.buttons() if button.startswith("❌")]


async def test_second_press_of_old_button_does_not_turn_back(admin, chats, db):
    """Дві копії /settings: у старій кнопка й далі обіцяє вимкнути."""
    await admin.send("/settings")
    old = admin.last_message()
    await admin.send("/settings")
    await admin.click("Discord")
    chats.on(EditMessageReplyMarkup).raises(TelegramBadRequest, "message is not modified")

    assert "вимкнено" in await admin.click("Discord", message=old)
    assert await db.get_settings() == Settings(discord=False)


# Модератори


async def test_admin_manages_moderators(admin, db):
    assert "555" in await admin.send("/addmod 555")
    assert await db.list_moderators() == [MODERATOR_ID, 555]
    assert "уже модератор" in await admin.send("/addmod 555")

    reply = await admin.send("/mods")
    assert str(MODERATOR_ID) in reply
    assert "555" in reply

    assert "555" in await admin.send("/delmod 555")
    assert await db.list_moderators() == [MODERATOR_ID]
    assert "немає серед модераторів" in await admin.send("/delmod 555")


async def test_mods_when_there_are_none(admin, db):
    await db.remove_moderator(MODERATOR_ID)
    reply = await admin.send("/mods")

    assert "Модераторів немає" in reply
    assert "/addmod 123456789" in reply


@pytest.mark.parametrize("command", ["/addmod", "/delmod"])
@pytest.mark.parametrize("args", ["", " @olenka", " -5", " 0", " 1 2", " ²", " " + "9" * 30])
async def test_wrong_moderator_id_shows_example(admin, db, command, args):
    assert f"{command} 123456789" in await admin.send(command + args)
    assert await db.list_moderators() == [MODERATOR_ID]


async def test_admin_does_not_become_moderator(admin, db):
    assert "адмін" in await admin.send(f"/addmod {ADMIN_ID}")
    assert await db.list_moderators() == [MODERATOR_ID]
