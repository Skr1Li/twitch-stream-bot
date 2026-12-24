# CLAUDE.md

**Before you start, read [SPEC.md](SPEC.md) and [PROGRESS.md](PROGRESS.md). When you finish, update PROGRESS.md.**

## Project

The bot watches Twitch streamers and posts about their streams to a Telegram channel and to Discord. It is controlled with commands in Telegram.

## Documents

| File | What is in it | When to change it |
|---|---|---|
| `SPEC.md` | what the bot must do | only when the requirements change; agree with the owner first |
| `CLAUDE.md` | how to work with the repository, up to 100 lines | when modules, commands or rules change |
| `PROGRESS.md` | state, plan, decisions with reasons, problems | after every stage, so that a new session can go on from there |
| `README.md` | what the bot can do, installation, setup, maintenance | when the behavior, commands or launch change |

All of them are in English. Don't repeat information between them, link to it. The exception: README.md briefly retells SPEC.md for people who install the bot. If they differ, SPEC.md is right.

## Modules

| Module | Purpose |
|---|---|
| `bot/__main__.py` | launch: settings, database, the check loop and the Telegram bot together |
| `bot/config.py` | reads and checks `.env` |
| `bot/models.py` | shared types: streamer, stream, settings |
| `bot/title_filter.py` | whether a stream title has the filter word in any form |
| `bot/db.py` | SQLite schema and all database queries |
| `bot/twitch.py` | Helix client: token, `/users`, `/streams` |
| `bot/tracker.py` | decides which stream is new and which is the same, and what to send where |
| `bot/poller.py` | the check loop |
| `bot/preview.py` | downloads the preview |
| `bot/notify_telegram.py` | posts to the Telegram channel |
| `bot/notify_discord.py` | posts to Discord as a bot or through a webhook |
| `bot/delivery.py` | how sending can end: delivered, not delivered, unknown |
| `bot/access.py` | finds the role by Telegram ID |
| `bot/handlers/` | commands and buttons; the table of who may do what is in `__init__.py` |
| `bot/texts.py` | all texts of the bot |
| `tests/` | tests |

## Commands

| Command | What it does |
|---|---|
| `uv sync` | installs the dependencies |
| `uv run --env-file .env python -m bot` | starts the bot, needs a filled-in `.env` |
| `uv run pytest` | runs the tests |
| `uv run ruff check .` | linter |
| `uv run ruff format .` | formatting |

README.md describes how to start the bot with Docker.

## Workflow

1. Work in the stages from PROGRESS.md, don't jump ahead.
2. First a failing test, then the code.
3. At the end of a stage: the tests and the linter pass, PROGRESS.md is updated, there is a separate commit.

## Code rules

- Types in all functions. Names are in English, comments and the bot's texts are in Ukrainian.
- `tracker.py` and `title_filter.py` don't use the network. Only `twitch.py`, `preview.py`, `notify_*.py` and `handlers/` do.
- Store time in UTC. Pass the current time to a function as a parameter so that tests don't wait.
- Escape everything that comes from Twitch or from a person before putting it into HTML.
- Check rights only through `access.py`, in the same way for commands and buttons.
- Keep the `httpx` logger at WARNING: at INFO it prints full addresses, and the webhook address contains a secret.

## Tests

- No network: replace HTTP with `httpx.MockTransport` and the Telegram bot with a fake object. A shared fixture blocks sockets.
- Every fixed bug gets its own test.

## Commits

- One stage, one commit. Small fixes between stages go separately.
- Messages are in English. The first line is a type and a summary, up to 72 characters, for example `feat: custom filter word`. Types: `feat`, `fix`, `test`, `docs`, `chore`.
- Don't add a `Co-Authored-By` line, even if the tool you work with suggests it.
- Look through `git diff --cached` before a commit: there must be no secrets.

## Don'ts

- The repository is public. Don't commit secrets (`.env`, tokens, the webhook address, the database file) or private details such as server names and paths on your computer.
- Don't run two copies of the bot with one token. Telegram gives commands to only one of them, and both would send notifications. Development needs a separate token and a test channel.
- Don't change SPEC.md without the owner's consent.
- Don't build or start containers without looking at `docker context show`: the context may point to a remote server.
