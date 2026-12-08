FROM ghcr.io/astral-sh/uv:0.9.18 AS uv
FROM python:3.11.18-alpine3.23
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY app ./app
RUN apk upgrade --no-cache \
    && uv sync --locked --no-dev --no-editable \
    && rm -rf /usr/local/lib/python3.11/site-packages \
    && adduser -D -u 10001 appuser \
    && mkdir -p /var/lib/prepzentra/quarantine \
    && chown appuser:appuser /var/lib/prepzentra/quarantine \
    && chmod 700 /var/lib/prepzentra/quarantine
COPY alembic.ini ./
COPY alembic ./alembic
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
