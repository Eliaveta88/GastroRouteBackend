# syntax=docker/dockerfile:1
FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml .
RUN uv sync --no-dev

COPY . .

EXPOSE 8000
ENV PYTHONPATH=/app
ENV GRANIAN_HOST=0.0.0.0
ENV GRANIAN_PORT=8000

ENTRYPOINT ["/bin/sh", "-c", "set -e && uv run alembic upgrade head && exec uv run granian --interface asgi main:app"]
