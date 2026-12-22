"""Який стрім новий, а який той самий, і куди про нього сповіщати."""

from datetime import timedelta

import pytest

from bot.models import Settings, Target
from bot.tracker import track_streams, wanted_targets
from tests.factories import NOW, OLENKA, TARAS, live, minutes

SECOND = timedelta(seconds=1)


async def check(db, now, *streams):
    """Одна вдала перевірка Twitch. Повертає номер запису для кожного стріму в ефірі."""
    on_air = await track_streams(
        db, await db.list_streamers(), {stream.user_id: stream for stream in streams}, now
    )
    return {stream.login: broadcast_id for broadcast_id, stream in on_air}


@pytest.fixture
async def tracked(db):
    await db.add_streamer(OLENKA)
    await db.add_streamer(TARAS)
    return db


async def test_same_stream_keeps_its_record(tracked):
    first = await check(tracked, NOW, live(OLENKA))
    second = await check(tracked, NOW + minutes(1), live(OLENKA))

    assert first == second
    assert set(first) == {"olenka_ua"}


async def test_streamers_do_not_share_records(tracked):
    on_air = await check(tracked, NOW, live(OLENKA), live(TARAS))

    assert on_air["olenka_ua"] != on_air["taras"]


async def test_finished_stream_is_not_on_air(tracked):
    await check(tracked, NOW, live(OLENKA))

    assert await check(tracked, NOW + minutes(1)) == {}
    assert (await tracked.latest_broadcasts())["101"].offline_since == NOW + minutes(1)


async def test_title_change_is_remembered(tracked):
    await check(tracked, NOW, live(OLENKA, title="Було"))
    await check(tracked, NOW + minutes(1), live(OLENKA, title="Стало"))

    assert (await tracked.latest_broadcasts())["101"].title == "Стало"


@pytest.mark.parametrize(
    ("pause", "is_same"),
    [(minutes(1), True), (minutes(10), True), (minutes(10) + SECOND, False), (minutes(600), False)],
)
async def test_stream_resumed_within_ten_minutes_is_the_same(tracked, pause, is_same):
    before = await check(tracked, NOW, live(OLENKA, stream_id="s-1"))
    gone_at = NOW + minutes(1)
    await check(tracked, gone_at)

    back = live(OLENKA, stream_id="s-2", started_at=gone_at + pause)
    after = await check(tracked, gone_at + pause + minutes(1), back)

    assert (after == before) is is_same


@pytest.mark.parametrize(("pause", "is_same"), [(minutes(10), True), (minutes(10) + SECOND, False)])
async def test_pause_nobody_saw_is_counted_from_last_sight(tracked, pause, is_same):
    """Бот був вимкнений або Twitch мовчав, тому кінця першого стріму ніхто не бачив."""
    before = await check(tracked, NOW, live(OLENKA, stream_id="s-1"))

    back = live(OLENKA, stream_id="s-2", started_at=NOW + pause)
    after = await check(tracked, NOW + pause + minutes(1), back)

    assert (after == before) is is_same


async def test_stream_that_keeps_breaking_stays_the_same(tracked):
    first = await check(tracked, NOW, live(OLENKA, stream_id="s-1"))
    await check(tracked, NOW + minutes(1))
    second = live(OLENKA, stream_id="s-2", started_at=NOW + minutes(9))
    await check(tracked, NOW + minutes(10), second)
    await check(tracked, NOW + minutes(11))
    third = live(OLENKA, stream_id="s-3", started_at=NOW + minutes(19))

    assert await check(tracked, NOW + minutes(20), third) == first


async def test_same_stream_id_is_the_same_after_any_pause(tracked):
    before = await check(tracked, NOW, live(OLENKA))
    await check(tracked, NOW + minutes(1))

    again = live(OLENKA, started_at=NOW + minutes(44))
    assert await check(tracked, NOW + minutes(45), again) == before


async def test_stream_after_the_break_is_on_air_again(tracked):
    await check(tracked, NOW, live(OLENKA))
    await check(tracked, NOW + minutes(1))
    await check(tracked, NOW + minutes(2), live(OLENKA))

    assert (await tracked.latest_broadcasts())["101"].offline_since is None


async def test_new_nick_is_saved(tracked):
    await check(tracked, NOW, live(OLENKA, login="olenka_live", name="OlenkaLive"))

    saved = {s.user_id: (s.login, s.name) for s in await tracked.list_streamers()}
    assert saved == {"101": ("olenka_live", "OlenkaLive"), "102": ("taras", "Taras")}


WORDS = {"filter_words": ("вишня", "полуниця")}
WITH = "Граємо на Полуниці"
WITHOUT = "Просто граємо"


@pytest.mark.parametrize(
    ("title", "settings", "targets"),
    [
        # Слова ще не задали
        (WITHOUT, Settings(), {Target.TELEGRAM, Target.DISCORD}),
        # Слова задано
        (WITH, Settings(**WORDS), {Target.TELEGRAM, Target.DISCORD}),
        (WITHOUT, Settings(**WORDS), {Target.TELEGRAM}),
        (WITHOUT, Settings(**WORDS, word_filter=False), {Target.TELEGRAM, Target.DISCORD}),
        # Telegram або Discord вимкнено
        (WITH, Settings(**WORDS, telegram=False), {Target.DISCORD}),
        (WITH, Settings(**WORDS, discord=False), {Target.TELEGRAM}),
        (WITHOUT, Settings(discord=False), {Target.TELEGRAM}),
        (WITH, Settings(**WORDS, telegram=False, discord=False), set()),
    ],
)
def test_targets_depend_on_title_and_settings(title, settings, targets):
    assert set(wanted_targets(title, settings)) == targets
