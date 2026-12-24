# PROGRESS

Updated 2026-12-24. The requirements are in [SPEC.md](SPEC.md), the rules for working with the repository are in [CLAUDE.md](CLAUDE.md).

## Now

The code is ready, all stages are done. Two steps are left:

1. Build the Docker image and check the container. This is the only item of SPEC.md that isn't done: 9.3. On 2026-12-23 the owner decided not to do it yet.
2. Fill in `.env` by following README.md and go through "Not checked with real tokens".

## Stages

| No. | Stage | What it adds | How it is checked | State |
|---|---|---|---|---|
| 0 | Documents | SPEC.md, CLAUDE.md, PROGRESS.md | the owner's consent | done |
| 1 | Filter | project skeleton, `.gitignore`, `.env.example`, title filter | all titles from section 5 of SPEC.md | done |
| 2 | Database | streamers, streams, sent notifications, moderators, settings | tests on a temporary database, including a restart | done |
| 3 | Twitch | token, channel search, stream requests, the "new or the same" decision | fake answers: a drop, 10 minutes, a Twitch failure, over 100 streamers | done |
| 4 | Notifications | preview, Telegram, Discord, a check every 60 seconds | no duplicates, the filter word during a stream, sending errors, pings | done |
| 5 | Commands | all commands, roles, settings buttons | rights of an admin, a moderator and others | done |
| 6 | Docker | Dockerfile, README.md | building the image, starting the container, the database after recreating it | files are ready, the build isn't checked |
| 7 | Review | a report on every item of SPEC.md | a full run of the tests and the linter | done, except 9.3 |
| 8 | Custom filter word | the `/filter` command; while there is no word, Discord gets all streams | cases and transliteration of different words, commands, process | done |
| 9 | Documentation | README.md: how the bot works, commands, filter, deployment and maintenance | the commands from README.md on a clean copy from GitHub, how the page looks | done, Docker commands aren't checked |
| 10 | Resilience | a broken stream, a hung Telegram or Discord, a shared nickname, an old webhook, a too long `/filter` | each failure was reproduced first, then came a test and a fix | done |
| 11 | Discord bot | `DISCORD_BOT_TOKEN` and `DISCORD_CHANNEL_ID` as an alternative to the webhook, a button in the message | the same tests for the bot and the webhook, process, a made-up token in the real Discord | done |
| 12 | Publication | all documents in English, the MIT license, instructions for strangers | the steps against the official documentation of Twitch, Telegram, Discord and Docker; every version of every file searched for secrets | done |

## Decisions

| Decision | Reason |
|---|---|
| The bot downloads the preview itself and doesn't follow redirects | When there is no preview, Twitch redirects to a grey placeholder with status 200. Given only a link, Telegram would show the placeholder instead of a text message. Checked with a request to the CDN on 2026-12-22 |
| The preview is attached as a file both in Telegram and in Discord | After the stream ends, the same link leads to a placeholder, and an old notification could show it |
| The bot doesn't wait for the preview to appear | On 2026-12-22, 58 of 59 recently started streams had one, including all 28 that were less than a minute old |
| The 10 minutes are counted from the first successful check without the stream to the `started_at` of the new one. If there was no such check, then from the last check where the stream was still on | Twitch documentation doesn't say if `stream_id` changes after a drop, so both cases are covered |
| The record of a notification appears in the database before sending, and is removed after a clear refusal | This way there are no duplicates even if the bot is killed while sending |
| A connection broken while sending, a 504 from Discord and an unreadable answer instead of Telegram mean "unknown if delivered", other errors mean "not delivered" | The first ones aren't repeated to avoid a duplicate, the others are repeated every minute (SPEC.md, 7.5 and 7.6) |
| If a service asks to wait, only this service is paused, until the first check after that time | The other service shouldn't wait because of the first one |
| If a service doesn't answer, the bot doesn't send there again until the end of the check | Otherwise one failure would lose the notifications about all new streams, and the other service would wait up to a minute for each of them |
| Connecting to Telegram has its own limit of 15 seconds. For this, the internal field `_connector_type` of aiogram is replaced | aiogram limits only the whole request, so it isn't clear if it has started. If an aiogram update removes this field, a test fails |
| The bot skips a stream with unclear data, and cancels the check only when all of them are unclear | One such stream used to stop the notifications about everyone |
| In Discord, the bot sends ordinary HTTP requests and keeps no connection | That's enough for notifications, and commands stay in Telegram. The price: the bot looks offline in the member list |
| `.env` has either a Discord bot or a webhook, never both | Two messages about one stream would be a duplicate, and choosing one silently would confuse people |
| After a 403 the Discord bot tries again every minute, after a 401 and a 404 it doesn't until a restart | Rights can be given in Discord while the bot is running. The token and the channel ID can only be changed in `.env` |
| The `User-Agent` for Discord names httpx | Discord requires the form `DiscordBot (address, version)` of the client library and may block other requests |
| `/filter` accepts up to 1000 characters | An expression built from 4000 characters takes 9 seconds, and the bot is stuck all this time. The owner agreed to the limit on 2026-12-23 (SPEC.md, 7.16) |
| The filter reads Latin letters and digits in two ways, by their look and by their sound | The Latin p among Cyrillic letters, as in "сеpвер", means "р", but in Polunytsia it means "п", so one way isn't enough |
| The forms of the filter word are built by rules, without a dictionary. Any ending at all won't do | An admin sets the word, so exceptions can't be listed in advance. With any ending allowed, the word "форма" would let "формат" through, and "полуниця" would let "полуничний" through. The agreed stack has no library for word forms |
| The filter doesn't split words written together in lower case. The exceptions are "РП" at the end and "на" in a hashtag | Otherwise "країна" would be found in "Україна" |
| A word in Latin letters is searched for in Latin titles without word forms | Rusty Lake is not Rust |
| `/filter` with a word turns the filter on at once, and the button in `/settings` doesn't turn it on without a word | Otherwise an admin would set a word and nothing would change, or would see a filter that is on but doesn't filter anything |
| Every change in the database is one SQL query with automatic commit | The check loop and the commands use one connection. Without transactions of several queries they can't commit each other's unfinished changes |
| `/list` asks Twitch directly and doesn't read the database | A streamer who was just added is shown as live at once, and when Twitch doesn't answer, the bot says so instead of showing old data |
| Who can use which command is written in one table in `bot/handlers/__init__.py`. If the role is forgotten, only an admin can use the command | A mistake in a new command won't open it to everyone |
| A button in `/settings` carries the new value, not "switch" | Pressing twice or using an old copy of the message doesn't turn the setting back |
| The bot reads environment variables, and `uv` or Docker loads the `.env` file | One dependency less, and everything works the same way locally and in Docker |
| `uv` with a lock file manages the dependencies, `ruff` is the linter, `pytest` runs the tests | The lock file gives the same versions in Docker |
| A wrong Telegram token or Twitch secret stops the launch, but a wrong Discord token, a deleted webhook or an unavailable channel doesn't | Without the first two the bot doesn't work at all, without the others half of it still works |
| When the bot is being stopped, it finishes the current check | Otherwise a notification that is being sent could be lost |
| Only what `.dockerignore` names gets into the image | An image can be built on a remote server, and `.env` must not get there |
| The bot starts with `docker build` and `docker run`, without compose | There is only one container |
| Secret scanning and push protection are on in the GitHub settings | The repository is public. If GitHub blocks a push, it has found something that looks like a token: remove it from the commit, don't skip the check |
| Commit messages are in English and have no co-author line. On 2026-12-24 the old ones were rewritten this way, so every commit got a new hash | The repository is public and its documentation is in English, and the owner doesn't need the co-author line. At that moment nobody had forked it |

## Known problems

- The Docker image has never been built. Without Docker, these parts were checked on 2026-12-24: both base images exist for Intel/AMD and ARM, all dependencies have ready-made Linux packages for both, and the dependency step from the Dockerfile works with exactly the files that go into the image.
- The filter doesn't know words that change irregularly (друг and друзями, серце and сердечко) and names that sound different from how they are written (Minecraft and майнкрафт). An admin adds such forms with commas and checks them with `/check`.
- The timestamp in the preview URL doesn't get around Twitch's own cache: a picture can be up to 5 minutes old. Checked on 2026-12-22.
- The docs are in English, but the bot's messages, its log and the comments in the code are in Ukrainian (SPEC.md, 6.4).

## Check against SPEC.md

Checked on 2026-12-24. 842 tests pass on Python 3.13, the linter is clean. The tests were last run on 3.12 before stage 8. The files in the table are in `tests/`.

"Process" means that the whole bot was started, with servers on localhost in place of Twitch, Telegram and Discord: commands, notifications, a restart, a stop while sending, a sudden shutdown, wrong tokens, a wrong `.env`. The scripts were temporary and aren't in the repository.

| Items | What checks them | State |
|---|---|---|
| 2.1 | tests on 3.13 (before stage 8 on 3.12 too), versions in `uv.lock` | done, except the Docker build |
| 2.2 | process | done |
| 2.3 | `test_config.py`, `git check-ignore` | done |
| 2.4 | `test_config.py`, `test_main.py`, process | done |
| 2.5 | `test_poller.py`, `test_main.py`, the log of the process | done |
| 3.1, 3.2 | `test_twitch.py`, `test_poller.py` | done |
| 3.3 | `test_twitch.py`, `test_poller.py`, process | done |
| 3.4, 3.5 | `test_poller.py`, `test_db.py`, process | done |
| 3.6 | `test_tracker.py`, `test_poller.py` | done |
| 4.1, 4.2, 4.5 | `test_notify_telegram.py`, `test_commands.py`, process | done |
| 4.3, 4.6 | `test_notify_discord.py`, process | done |
| 4.4 | `test_preview.py`, the real Twitch CDN | done |
| 5.1, 5.3, 5.5 | `test_poller.py`, `test_tracker.py`, `test_db.py`, `test_commands.py`, process | done |
| 5.2, 5.4 | `test_title_filter.py`, every example from SPEC.md | done |
| 6.1–6.4 | `test_roles.py`, `test_commands.py`, process | done |
| 7.1–7.3, 7.5–7.8, 7.10, 7.17 | `test_poller.py` | done |
| 7.4 | `test_tracker.py`, `test_commands.py` | done |
| 7.9 | `test_notify_telegram.py`, `test_notify_discord.py` | done |
| 7.11–7.16 | `test_commands.py`, `test_roles.py` | done |
| 8.1 | the tests above, `conftest.py` blocks the network | done |
| 8.2, 8.3 | README.md, CLAUDE.md | done |
| 9.1, 9.2, 9.4 | this file | done |
| 9.3 | only without Docker: the same files and dependencies that go into the image passed the process check | **not checked** |

## Not checked with real tokens

With tokens that are known to be wrong, the real Twitch, Telegram and Discord refused in the way the bot expects. With real ones, these haven't been checked:

- getting and replacing the Twitch token, the answers of `/users` and `/streams`;
- whether `stream_id` changes after a stream drops;
- the filter on real stream titles;
- posting to the Telegram channel and the bot's rights there;
- the Discord bot: the invite link, its rights in the channel, the button;
- how the embed looks in Discord, and that it doesn't ping anyone;
- commands and buttons in a real chat;
- the names of buttons and menus of Twitch, Telegram and Discord mentioned in README.md.
