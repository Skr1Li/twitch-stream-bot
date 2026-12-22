# Перший етап ставить залежності, у готовому образі uv уже немає
FROM python:3.13-slim AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN UV_PYTHON_DOWNLOADS=never uv sync --frozen --no-dev --no-cache --compile-bytecode

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATABASE_PATH=/data/bot.db
WORKDIR /app
# Бот працює без прав root, писати може лише в /data
RUN useradd --uid 1000 --no-create-home bot && install --directory --owner=bot --group=bot /data
COPY --from=dependencies /app/.venv .venv
COPY bot bot
USER bot
CMD [".venv/bin/python", "-m", "bot"]
