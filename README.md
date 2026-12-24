# Twitch stream notifier

Watches the Twitch streamers you choose and posts to a Telegram channel and to Discord when one of them goes live. You control it with commands in Telegram.

A notification looks like this:

```
[ stream preview ]
🔴 Olenka в ефірі
Граємо на Полуниці до ранку
Гра: Minecraft
[ Дивитися стрім ]
```

The bot itself speaks Ukrainian: "в ефірі" means "is live", "Гра" is "Game", "Дивитися стрім" is "Watch the stream". Its messages are in [bot/texts.py](bot/texts.py) if you want to translate them.

Everyone runs their own copy, with their own channel, Discord server and list of streamers. [Install the bot](#installation) first, then [set it up](#setup).

## Features

- Checks Twitch every 60 seconds.
- Posts the preview, the stream title, the game and a button that opens the stream.
- Posts to Discord as your own Discord bot or through a webhook.
- Can limit Discord to streams with a certain word in the title.
- Announces each stream once, even after a restart. A stream that drops and comes back within 10 minutes counts as the same one.
- Has separate rights for admins and moderators.

## Installation

### What you need

- a computer or server with a 64-bit system that is always on;
- [Docker](https://docs.docker.com/get-started/get-docker/) and [Git](https://git-scm.com/downloads). On a Linux server, install [Docker Engine](https://docs.docker.com/engine/install/);
- a Telegram channel where you can add admins;
- a Twitch account with a verified email;
- a Discord server that you manage.

You don't need a domain or open ports: the bot itself connects to Twitch, Telegram and Discord.

Only want Telegram, or only Discord? See [Use only one of them](#use-only-one-of-them).

Type the commands below in a terminal. On Windows, use PowerShell.

### 1. Download the code

```bash
git clone https://github.com/Skr1Li/twitch-stream-bot.git
cd twitch-stream-bot
```

Run all the following commands in this folder.

### 2. Fill in `.env`

Make the file from the example:

```bash
cp .env.example .env
```

Open `.env` in a text editor. Its name starts with a dot, so your file manager may hide it. Then open it from the terminal: `nano .env` on Linux and macOS, `notepad .env` on Windows.

A filled-in file looks like this (the values are made up):

```
TELEGRAM_BOT_TOKEN=123456789:AbCdEf
TELEGRAM_CHANNEL_ID=@your_channel
ADMIN_IDS=0
TWITCH_CLIENT_ID=abc123
TWITCH_CLIENT_SECRET=def456
DISCORD_BOT_TOKEN=abc.def.ghi
DISCORD_CHANNEL_ID=1234567890123456789
DISCORD_WEBHOOK_URL=
```

Write each value right after `=`, without quotes and without comments on the same line. Don't show this file to anyone: whoever has these values controls your bots. Git ignores the file, so it won't get to GitHub by accident.

The sections below explain where to get each value.

#### Telegram bot: `TELEGRAM_BOT_TOKEN`

1. Open [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Choose a name and a username. The username must end in `bot`.
3. BotFather sends a token that looks like `123456789:AbCdEf`. This is `TELEGRAM_BOT_TOKEN`.

#### Telegram channel: `TELEGRAM_CHANNEL_ID`

1. Open the channel settings, go to Administrators and add a new one.
2. Find your bot by its username. It needs only one right: to post messages.
3. For a public channel, write `@channel_name`.
4. A private channel needs a numeric ID. Copy the link to any post, for example `https://t.me/c/1234567890/15`, and put `-100` before the number after `/c/`. The result is `-1001234567890`.

#### Admins: `ADMIN_IDS`

Admins control the bot. You need a numeric Telegram ID here, not a username. The bot itself will show you yours, so write `0` for now and replace it in [step 4](#4-become-an-admin).

#### Twitch: `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET`

1. Turn on two-factor authentication in the [security settings](https://www.twitch.tv/settings/security) of your Twitch account. Without it, you can't register an application.
2. Open [dev.twitch.tv/console/apps](https://dev.twitch.tv/console/apps) and click "Register Your Application".
3. Fill in the form:
   - Name: any name that isn't taken;
   - OAuth Redirect URLs: enter `http://localhost:3000` and click "Add". The bot doesn't use this address, but the field is required;
   - Category: for example, Chat Bot;
   - Client Type: Confidential, otherwise you won't get a secret.
4. Click "Create", then "Manage" next to the application. The Client ID is there.
5. Click "New Secret" and copy the secret right away. Each new secret cancels the previous one.

#### Discord: a bot or a webhook

Choose one and leave the other empty.

| | Bot | Webhook |
|---|---|---|
| Who posts | your bot, with its own name and avatar | the webhook, with the name and avatar you give it |
| How to open the stream | a button | a link |
| Setup | six steps | two steps |

##### Bot: `DISCORD_BOT_TOKEN` and `DISCORD_CHANNEL_ID`

1. [Create an application](https://discord.com/developers/applications?new_application=true) in the Discord Developer Portal. Its name becomes the name of the bot.
2. On the "General Information" page, copy the Application ID.
3. On the "Bot" page, click "Reset Token" and copy the token. This is `DISCORD_BOT_TOKEN`. Discord won't show it again.
4. Add the bot to your server. Replace `APPLICATION_ID` in this address with your ID and open it in a browser:

   ```
   https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot&permissions=52224
   ```

   You need the Manage Server permission. The bot asks only for what it uses: to view channels, send messages, embed links and attach files.
5. In Discord, right-click the channel for notifications and choose "Copy Link". The last number in the link is `DISCORD_CHANNEL_ID`: in `https://discord.com/channels/111/222` it is `222`.
6. If the channel is private, add the bot in the channel's permissions.

The bot looks offline in the member list. This is normal: it doesn't need a permanent connection to post.

##### Webhook: `DISCORD_WEBHOOK_URL`

1. Open Server Settings, then Integrations, then Webhooks. You need the Manage Webhooks permission.
2. Click "Create Webhook" or "New Webhook", choose the channel and click "Copy Webhook URL".

Anyone who knows this address can post to the channel.

### 3. Start the bot

Build the image and start the container:

```bash
docker build -t twitch-bot .
docker run -d --name twitch-bot --restart unless-stopped --env-file .env -v twitch-bot-data:/data twitch-bot
```

Look at the log:

```bash
docker logs -f twitch-bot
```

The line `Run polling for bot` means that the bot works. Press Ctrl+C to leave the log, the bot keeps running. If you see an error instead, go to [Troubleshooting](#troubleshooting).

After a crash or a server restart, the bot starts by itself. If you use Docker Desktop, also turn on "Start Docker Desktop when you sign in to your computer" in its settings.

### 4. Become an admin

1. Find your bot in Telegram by its username and send it `/start`. It shows your Telegram ID.
2. Put this number in `.env` instead of `0`: `ADMIN_IDS=123456789`. Separate several admins with commas.
3. [Recreate the container](#change-env) so that the bot sees the change.
4. Send `/start` again. The answer must now have `Роль: адмін`, which means "Role: admin".

The bot is ready. Next, [set it up](#setup).

### Without Docker

This is an easy way to try the bot on your computer. Follow steps 1 and 2, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run this instead of step 3:

```bash
uv run --no-dev --env-file .env python -m bot
```

uv installs Python and everything else by itself. The bot works while the terminal is open, and Ctrl+C stops it. After you change `.env`, stop the bot and run the command again. The database is in `data/bot.db`.

## Setup

Send commands to the bot in a private chat: it doesn't answer in groups and channels. Strangers can write to the bot too, but it only shows them their own Telegram ID.

### Add streamers

Send `/add` with a nickname or a channel link: `/add olenka_ua`. To test the notifications right away, add someone who is live now: the bot will post within a minute.

`/list` shows everyone on the list, and `/remove olenka_ua` removes a streamer.

### Choose where to post

`/settings` shows buttons that turn Telegram, Discord and the word filter on and off.

#### Use only one of them

`.env` must have a value for both the Telegram channel and Discord. Write a placeholder for the one you don't need, then turn it off in `/settings`:

| What you don't need | What to write in `.env` |
|---|---|
| Discord | `DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/0/0` |
| Telegram channel | `TELEGRAM_CHANNEL_ID=-1` |

You still need the Telegram bot, because it takes the commands.

### Filter Discord by a word

At first, Discord gets all streams. To keep only the streams with a certain word in the title, set the word: `/filter Minecraft`. The filter doesn't change what goes to Telegram.

Separate several words or phrases with commas, one of them is enough: `/filter Minecraft, майнкрафт`. New words replace the old ones. All of them together must fit in 1000 characters.

- **A word in Latin letters** is searched for as it is, in upper or lower case. `Minecraft` finds MINECRAFT, Minecraaaft and MinecraftRP, but not Minecrafting.
- **A Ukrainian word** is also found in other forms, in Latin letters and with some letters replaced. `полуниця` finds "на Полуниці", "полуничка", "Polunytsia", "P0lun1tsa", "ПОЛУНИИИЦЯ" and "ПолуницяРП".
- **Irregular forms** (друг and друзями) and names that sound different from how they are written (Minecraft and майнкрафт) have to be added separately.

To see if a title passes, send `/check` with this title. To stop filtering, turn the filter off in `/settings`.

### Add moderators

Moderators manage the list of streamers and check titles. Ask the person to send `/start` to your bot and tell you the ID it shows. Then send `/addmod` with this ID.

### All commands

| Command | What it does | Who can use it |
|---|---|---|
| `/start` | shows your Telegram ID and role | everyone |
| `/add olenka_ua` | adds a streamer by nickname or channel link | admin, moderator |
| `/remove olenka_ua` | removes a streamer | admin, moderator |
| `/list` | shows who is live and the rest of the list | admin, moderator |
| `/check Playing till dawn` | says if this title passes the filter | admin, moderator |
| `/filter Minecraft` | sets the filter words; without a word, shows the current ones | admin |
| `/settings` | buttons that turn Telegram, Discord and the filter on and off | admin |
| `/addmod 123456789` | adds a moderator by Telegram ID | admin |
| `/delmod 123456789` | removes a moderator | admin |
| `/mods` | shows the moderators | admin |

## Maintenance

| What to do | Command |
|---|---|
| look at the log | `docker logs -f twitch-bot` |
| stop the bot | `docker stop twitch-bot` |
| start it again | `docker start twitch-bot` |

Don't start a second copy with the same Telegram token, even on another computer: every notification would come twice.

### Change `.env`

`docker restart` doesn't read `.env` again, so the container has to be recreated:

```bash
docker stop twitch-bot
docker rm twitch-bot
docker run -d --name twitch-bot --restart unless-stopped --env-file .env -v twitch-bot-data:/data twitch-bot
```

The streamers, moderators and settings stay, because they are in the `twitch-bot-data` volume.

### Update the bot

```bash
git pull
docker build -t twitch-bot .
docker stop twitch-bot
docker rm twitch-bot
docker run -d --name twitch-bot --restart unless-stopped --env-file .env -v twitch-bot-data:/data twitch-bot
```

### Delete the bot

```bash
docker stop twitch-bot
docker rm twitch-bot
docker volume rm twitch-bot-data
```

The last command deletes the streamers, moderators and settings for good.

## Troubleshooting

The reason is usually in the log: `docker logs twitch-bot`. The bot writes its own messages in Ukrainian, and this table explains them.

| What you see | Why | What to do |
|---|---|---|
| `Бот не запустився. Виправте у файлі .env` | a value in `.env` is missing or wrong | fix the variables named below this line |
| `Discord: заповнено і бота, і вебхук` | both the Discord bot and the webhook are filled in | leave one of them |
| `Telegram не прийняв TELEGRAM_BOT_TOKEN` | the token is wrong or revoked | get the token from [@BotFather](https://t.me/BotFather) again |
| `Twitch не прийняв TWITCH_CLIENT_ID або TWITCH_CLIENT_SECRET` | the values are wrong, or the secret was replaced | copy the Client ID and create a new secret |
| `chat not found` | wrong `TELEGRAM_CHANNEL_ID` | check the channel ID |
| `need administrator rights` | the Telegram bot isn't an admin of the channel or can't post | make it an admin with the right to post |
| `Discord не прийняв DISCORD_BOT_TOKEN` | the token is wrong or was reset | reset the token and copy the new one |
| `у Discord немає каналу DISCORD_CHANNEL_ID` | the ID is wrong, or the channel was deleted | copy the channel link again |
| `бот Discord не має доступу до каналу або права писати в ньому` | the Discord bot isn't on the server or can't post in the channel | add it to the server and let it view the channel and send messages |
| `вебхук Discord видалено або адреса неправильна` | the webhook doesn't exist | create a new webhook and copy its address |
| `Conflict: terminated by other getUpdates request` | another copy of the bot is running | stop one of them |
| `Перевірку пропущено` | Twitch didn't answer this time | nothing, the next check is in a minute |
| the bot answers `Це може робити лише адмін` | your ID isn't in `ADMIN_IDS`, or the container is still the old one | repeat [step 4](#4-become-an-admin) |
| no errors, but Discord is silent | the filter doesn't let the title through, or Discord is turned off | check the title with `/check` and the buttons in `/settings` |
| Docker says `permission denied` | on Linux, your user may not use Docker | write `sudo` before the command |
| Docker says `failed to connect to the docker API` or `Cannot connect to the Docker daemon` | Docker isn't running | start Docker Desktop, or run `sudo systemctl start docker` on a server |
| Docker says `The container name "/twitch-bot" is already in use` | the container already exists | [recreate it](#change-env) |

After fixing `.env`, always [recreate the container](#change-env).

## How it works

```mermaid
flowchart LR
    twitch["Twitch"] -->|"who is live"| bot["Bot"]
    people["Admins and moderators"] -->|"commands"| bot
    bot <-->|"what was already sent"| db[("SQLite database")]
    bot -->|"all streams"| telegram["Telegram channel"]
    bot -->|"all, or only with the filter word"| discord["Discord"]
```

Every minute the bot:

1. asks Twitch who on the list is live;
2. compares the answer with the database and decides if the stream is new or still the same;
3. works out where to post about it and where it already has;
4. downloads a fresh preview and posts.

It does this for the whole length of a stream. So if the filter word appears in the title halfway through, the Discord notification comes at that moment.

| What happened | What the bot does |
|---|---|
| Twitch didn't answer | skips the check and doesn't treat the streams as ended |
| Telegram or Discord refused the message | tries again every minute while the stream is on, and posts to the other one as usual |
| The connection broke while sending | doesn't repeat, because the message may have arrived: a rare miss is better than a duplicate |
| The bot was restarted | goes on from the same place without duplicates |

[SPEC.md](SPEC.md), section 7, describes the other cases.

Everything the bot remembers is in one database file. With Docker, the file is in the `twitch-bot-data` volume, so it survives restarts and updates.

## For developers

Python 3.12+, aiogram 3, httpx, SQLite through aiosqlite, Docker.

| File | What is in it |
|---|---|
| [SPEC.md](SPEC.md) | exact requirements, including all edge cases |
| [CLAUDE.md](CLAUDE.md) | modules, tests, linter, code and commit rules |
| [PROGRESS.md](PROGRESS.md) | project state, decisions and their reasons, what hasn't been checked yet |

## License

[MIT](LICENSE)
