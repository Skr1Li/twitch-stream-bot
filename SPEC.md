# SPEC: Twitch stream notifier

This file says what the bot must do. How to work with the code is in [CLAUDE.md](CLAUDE.md), the current state and the reasons behind decisions are in [PROGRESS.md](PROGRESS.md).

The file changes only when the requirements change, and only after the owner agrees.

## 1. Purpose

1.1. The bot watches chosen Twitch streamers and posts notifications about their streams to a Telegram channel and to Discord.

1.2. The bot is controlled in Telegram.

1.3. Out of scope: notifications about the end of a stream, editing or deleting sent notifications, several channels or webhooks.

## 2. Technical requirements

2.1. Stack: Python 3.12+, aiogram 3, httpx, SQLite through aiosqlite, Docker.

2.2. One process: the Twitch check and the Telegram bot run together.

2.3. Tokens and admin IDs are kept in `.env`. The repository has an example, `.env.example`, and `.env` is listed in `.gitignore`.

2.4. If a variable in `.env` is missing or wrong, the bot doesn't start and says which variable to fix. For Discord, `.env` has either a bot or a webhook. If there is neither, or both are filled in, the bot doesn't start and explains what to fix.

2.5. Tokens, the Twitch secret and the webhook address never get into the logs.

## 3. Checking streams

3.1. Every 60 seconds the bot asks the Twitch Helix API (`GET /streams`, up to 100 streamers per request) with an app access token.

3.2. When the token expires, the bot gets a new one by itself.

3.3. If Twitch doesn't answer, the bot skips the check and doesn't treat the streams as ended.

3.4. The bot announces each stream once: once in Telegram and once in Discord.

3.5. The bot stores the `stream_id` and where the notification was already sent. There are no duplicates after a restart.

3.6. If a stream drops and comes back within 10 minutes, it is the same stream, even with a new `stream_id`.

## 4. Notifications

4.1. Telegram: the preview, the streamer's name, the stream title, the game and the "Дивитися стрім" button.

```
[ stream preview ]
🔴 Olenka в ефірі
Граємо на Полуниці до ранку
Гра: Minecraft
[ Дивитися стрім ]
```

4.2. If the preview is unavailable, Telegram gets a text message with the same data and the button.

4.3. Discord: an embed with the same data. A bot or a webhook posts it, depending on what is filled in `.env`. A bot adds the "Дивитися стрім" button, a webhook adds a link instead. If the preview is unavailable, the embed has no picture.

4.4. The bot adds a timestamp to the preview URL so that an old picture from the cache isn't shown.

4.5. Stream titles are escaped in HTML for Telegram. So are the streamer's name, the game and the text that a person typed in a command.

4.6. In Discord, a stream title can't ping anyone: not `@everyone`, not `@here`, not a person or a role.

## 5. Word filter

5.1. An admin sets a word with `/filter`. Then Discord gets a notification only if this word is in the stream title. Telegram gets notifications about all streams.

5.2. Several words are separated with commas: one of them is enough.

5.3. While there is no word, or the filter is turned off in `/settings`, Discord gets all streams too. At first there is no word.

5.4. The filter knows grammatical cases, diminutives, transliteration and replaced letters. For the word "полуниця":

- pass: на Полуниці, полуничка, Polunytsia, P0lun1tsa, ПОЛУНИИИЦЯ, ПолуницяРП;
- don't pass: полуничний, полум'я.

5.5. If the word appears in the title during the stream, the notification is sent at that moment, once.

## 6. Commands and roles

6.1. Commands work in private messages to the bot. In groups and channels the bot doesn't answer them.

6.2. Access:

| Command | What it does | Admin | Moderator | Others |
|---|---|:-:|:-:|:-:|
| `/start` | shows people their Telegram ID and role | ✓ | ✓ | ✓ |
| `/add <nickname or link>` | checks that the channel exists and adds the streamer | ✓ | ✓ | |
| `/remove <nickname>` | removes the streamer | ✓ | ✓ | |
| `/list` | shows who is live, and the rest of the list below | ✓ | ✓ | |
| `/check <title>` | says if the title passes the filter | ✓ | ✓ | |
| `/filter <word>` | sets one or several filter words; without a parameter, shows what is set | ✓ | | |
| `/settings` | buttons that turn Telegram, Discord and the filter on and off | ✓ | | |
| `/addmod <id>` | adds a moderator | ✓ | | |
| `/delmod <id>` | removes a moderator | ✓ | | |
| `/mods` | shows the moderators | ✓ | | |

6.3. Rights depend on the Telegram ID, not on the username. The bot checks them both for commands and for button presses.

6.4. The bot's interface is in Ukrainian.

## 7. Edge cases

| No. | Situation | What the bot does |
|---|---|---|
| 7.1 | A stream is already on when the bot starts or the streamer has just been added | Announces it during the next check if it hasn't yet |
| 7.2 | During streams, someone turned on Telegram or Discord, turned off the filter or changed its word | The same: announces there the streams that are still on and weren't announced there |
| 7.3 | A streamer was removed and added again during the same stream | Doesn't repeat the notification |
| 7.4 | A streamer changed the nickname on Twitch | Keeps watching, because it remembers the channel ID |
| 7.5 | Telegram or Discord answered with an error | Posts to the other one as usual and tries this one again every minute while the stream is on |
| 7.6 | The connection broke while sending, and it's unknown if the notification arrived | Treats it as sent: a rare miss is better than a duplicate |
| 7.7 | The Discord bot token is wrong, or the channel or webhook was deleted | Writes an error to the log and doesn't try Discord again until a restart |
| 7.8 | There are over 100 streamers, and some of the requests failed | Skips the whole check |
| 7.9 | A stream has no title or game | Leaves this line out of the notification |
| 7.10 | The filter word disappeared from the title and appeared again | Doesn't send a second notification |
| 7.11 | Twitch doesn't answer during `/add` | Asks to try later and adds nobody |
| 7.12 | The channel doesn't exist, is already on the list, or the command has no parameter | Explains what is wrong and shows an example |
| 7.13 | Someone who isn't an admin pressed a button in `/settings` | Refuses and changes nothing |
| 7.14 | The filter is being turned on, but there is no word yet | Asks to set a word first |
| 7.15 | The word for `/filter` has no letters or digits | Explains what is wrong and keeps the previous words |
| 7.16 | The text for `/filter` is longer than 1000 characters | Says that it's too long and keeps the previous words |
| 7.17 | The Discord bot has no rights in the channel | Tries again every minute |

## 8. Tests and documentation

8.1. Tests check the filter (titles that must pass and titles that must not), the absence of duplicates, the filter word appearing during a stream, and the rights of admins and moderators. Tests don't use the network.

8.2. All documentation is in English. `README.md` explains where to get the Telegram token ([@BotFather](https://t.me/BotFather)), the Twitch Client ID and Secret (dev.twitch.tv/console/apps) and the Discord bot token or webhook, how to make the bot an admin of the channel, and how to start it with Docker.

8.3. How to keep the documents, the order of stages and the commit rules are described in CLAUDE.md.

## 9. Definition of done

9.1. Tests and the linter pass.

9.2. Every item of sections 2–8 has been checked, and the result is in PROGRESS.md.

9.3. The container starts by following README.md. The streamers, moderators and settings stay after it is recreated.

9.4. The summary names separately what hasn't been checked with real tokens.
