"""База: що вона пам'ятає після перезапуску й чого не дає зробити двічі."""

from bot.db import open_database
from bot.models import Setting, Settings, Target
from tests.factories import NOW, OLENKA, TARAS, live, minutes


async def test_data_survives_restart(db_path):
    async with open_database(db_path) as db:
        await db.add_streamer(OLENKA)
        await db.add_moderator(555)
        await db.set_setting(Setting.DISCORD, False)

    async with open_database(db_path) as db:
        assert await db.list_streamers() == [OLENKA]
        assert await db.list_moderators() == [555]
        assert await db.get_settings() == Settings(discord=False)


async def test_database_folder_is_created(tmp_path):
    async with open_database(tmp_path / "нова" / "тека" / "bot.db") as db:
        assert await db.list_streamers() == []


# Стрімери


async def test_streamers_are_listed_by_login(db):
    await db.add_streamer(TARAS)
    await db.add_streamer(OLENKA)

    assert await db.list_streamers() == [OLENKA, TARAS]


async def test_channel_is_added_only_once(db):
    assert await db.add_streamer(OLENKA) is True
    assert await db.add_streamer(OLENKA) is False
    assert await db.list_streamers() == [OLENKA]


async def test_removing_returns_removed_streamer(db):
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)

    assert await db.remove_streamer("olenka_ua") == OLENKA
    assert await db.list_streamers() == [TARAS]


async def test_removing_unknown_streamer_changes_nothing(db):
    await db.add_streamer(TARAS)

    assert await db.remove_streamer("olenka_ua") is None
    assert await db.list_streamers() == [TARAS]


async def test_renamed_channel_is_found_by_new_login(db):
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)

    await db.rename_streamer("101", login="olenka_live", name="OlenkaLive")

    assert [s.login for s in await db.list_streamers()] == ["olenka_live", "taras"]
    removed = await db.remove_streamer("olenka_live")
    assert removed is not None
    assert removed.name == "OlenkaLive"


# Модератори


async def test_moderator_is_added_only_once(db):
    assert await db.add_moderator(777) is True
    assert await db.add_moderator(555) is True
    assert await db.add_moderator(777) is False
    assert await db.list_moderators() == [555, 777]


async def test_removed_moderator_is_forgotten(db):
    await db.add_moderator(555)
    await db.add_moderator(777)

    assert await db.remove_moderator(555) is True
    assert await db.remove_moderator(555) is False
    assert await db.is_moderator(555) is False
    assert await db.is_moderator(777) is True


# Налаштування


async def test_by_default_everything_is_sent(db):
    settings = await db.get_settings()

    assert (settings.telegram, settings.discord) == (True, True)
    assert settings.active_words == ()


async def test_switch_changes_only_its_setting(db):
    await db.set_setting(Setting.WORD_FILTER, False)
    assert await db.get_settings() == Settings(telegram=True, discord=True, word_filter=False)

    await db.set_setting(Setting.WORD_FILTER, True)
    await db.set_setting(Setting.TELEGRAM, False)
    assert await db.get_settings() == Settings(telegram=False, discord=True, word_filter=True)


async def test_filter_words_are_replaced_and_survive_switching_off(db):
    await db.set_filter_words(("вишня",))
    await db.set_filter_words(("полуниця", "Темний ліс"))
    assert (await db.get_settings()).active_words == ("полуниця", "Темний ліс")

    await db.set_setting(Setting.WORD_FILTER, False)
    settings = await db.get_settings()
    assert settings.active_words == ()
    assert settings.filter_words == ("полуниця", "Темний ліс")


async def test_setting_of_older_version_is_ignored(db_path):
    async with open_database(db_path) as db:
        await db.set_setting("forgotten_setting", False)
    async with open_database(db_path) as db:
        assert await db.get_settings() == Settings()


# Стріми


async def test_broadcast_keeps_what_twitch_said(db):
    stream = live(title="На Полуниці", game="Minecraft", started_at=NOW - minutes(5))
    broadcast_id = await db.add_broadcast(stream, NOW)

    saved = (await db.latest_broadcasts())["101"]
    assert saved.id == broadcast_id
    assert saved.stream_id == stream.stream_id
    assert (saved.title, saved.game) == ("На Полуниці", "Minecraft")
    assert saved.started_at == NOW - minutes(5)
    assert saved.last_seen_at == NOW
    assert saved.offline_since is None


async def test_latest_broadcast_is_kept_per_streamer(db):
    await db.add_broadcast(live(OLENKA, stream_id="old"), NOW)
    await db.add_broadcast(live(TARAS, stream_id="taras"), NOW)
    await db.add_broadcast(live(OLENKA, stream_id="new"), NOW)

    latest = await db.latest_broadcasts()
    assert {user_id: b.stream_id for user_id, b in latest.items()} == {"101": "new", "102": "taras"}


async def test_offline_moment_is_the_first_one(db):
    broadcast_id = await db.add_broadcast(live(), NOW)

    await db.mark_offline(broadcast_id, NOW + minutes(1))
    await db.mark_offline(broadcast_id, NOW + minutes(2))

    assert (await db.latest_broadcasts())["101"].offline_since == NOW + minutes(1)


async def test_update_brings_broadcast_back_on_air(db):
    broadcast_id = await db.add_broadcast(live(stream_id="s-1", title="Було"), NOW)
    await db.mark_offline(broadcast_id, NOW + minutes(1))

    resumed = live(stream_id="s-2", title="Стало", game="Chess", started_at=NOW + minutes(2))
    await db.update_broadcast(broadcast_id, resumed, NOW + minutes(3))

    saved = (await db.latest_broadcasts())["101"]
    assert (saved.id, saved.stream_id, saved.title, saved.game) == (
        broadcast_id,
        "s-2",
        "Стало",
        "Chess",
    )
    assert saved.started_at == NOW + minutes(2)
    assert saved.last_seen_at == NOW + minutes(3)
    assert saved.offline_since is None


# Надіслані сповіщення


async def test_notification_is_claimed_once_per_target(db):
    first = await db.add_broadcast(live(OLENKA), NOW)
    second = await db.add_broadcast(live(TARAS), NOW)

    assert await db.claim_notification(first, Target.TELEGRAM) is True
    assert await db.claim_notification(first, Target.TELEGRAM) is False
    assert await db.claim_notification(first, Target.DISCORD) is True
    assert await db.claim_notification(second, Target.TELEGRAM) is True
    assert await db.notified_targets(first) == {Target.TELEGRAM, Target.DISCORD}
    assert await db.notified_targets(second) == {Target.TELEGRAM}


async def test_claimed_notification_survives_restart(db_path):
    async with open_database(db_path) as db:
        broadcast_id = await db.add_broadcast(live(), NOW)
        await db.claim_notification(broadcast_id, Target.TELEGRAM)

    async with open_database(db_path) as db:
        assert await db.claim_notification(broadcast_id, Target.TELEGRAM) is False


async def test_released_notification_can_be_claimed_again(db):
    broadcast_id = await db.add_broadcast(live(), NOW)
    await db.claim_notification(broadcast_id, Target.TELEGRAM)
    await db.claim_notification(broadcast_id, Target.DISCORD)

    await db.release_notification(broadcast_id, Target.DISCORD)

    assert await db.notified_targets(broadcast_id) == {Target.TELEGRAM}
    assert await db.claim_notification(broadcast_id, Target.DISCORD) is True


async def test_removing_streamer_keeps_sent_notifications(db):
    await db.add_streamer(OLENKA)
    broadcast_id = await db.add_broadcast(live(), NOW)
    await db.claim_notification(broadcast_id, Target.TELEGRAM)

    await db.remove_streamer("olenka_ua")
    await db.add_streamer(OLENKA)

    assert (await db.latest_broadcasts())["101"].id == broadcast_id
    assert await db.notified_targets(broadcast_id) == {Target.TELEGRAM}
