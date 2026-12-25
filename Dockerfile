FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:${PATH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium fonts-noto-core tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --python /usr/local/bin/python

COPY config.json export_budgetpulse.py ./
COPY app/ ./app/
RUN mkdir -p /app/data && chown appuser:appuser /app/data

USER appuser
EXPOSE 8050
CMD ["uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "8050"]
