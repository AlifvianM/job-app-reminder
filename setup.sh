#!/usr/bin/env bash
set -e

echo "=== Hermes Setup ==="

# 1. Copy .env
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env — fill in TELEGRAM_BOT_TOKEN and DATABASE_URL before running."
else
  echo ".env already exists, skipping."
fi

# 2. Create virtualenv and install dependencies with uv
if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/"
  exit 1
fi

uv sync
echo "Dependencies installed into .venv."

echo ""
echo "Next steps:"
echo "  1. Edit .env — set TELEGRAM_BOT_TOKEN and DATABASE_URL"
echo "  2. Start PostgreSQL:  docker-compose up -d db"
echo "  3. Run the bot:       uv run python -m bot.main"
echo ""
echo "Or run everything with Docker:  docker-compose up --build"
