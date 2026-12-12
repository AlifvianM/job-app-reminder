FROM python:3.12-slim

# Node.js is only needed for the Claude Code CLI (`claude -p`) used by email monitoring.
RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs npm ca-certificates \
    && npm install -g @anthropic-ai/claude-code@2.1.339 \
    && npm cache clean --force \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.7.3 /uv /usr/local/bin/uv

# Run as a non-root user; ~/.claude is created here at runtime.
RUN useradd --create-home --shell /bin/bash hermes
WORKDIR /app
RUN chown hermes:hermes /app
USER hermes

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

COPY --chown=hermes:hermes pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY --chown=hermes:hermes . .

ENV PATH="/app/.venv/bin:$PATH"

CMD ["python", "-m", "bot.main"]
