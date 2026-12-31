# syntax=docker/dockerfile:1.7
# ---- build stage: compile wheels from the locked dependency set
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.lock pyproject.toml ./
# Every file must match the fingerprint in the lock, so a tampered or replaced package stops the build.
RUN pip wheel --require-hashes --only-binary=:all: --wheel-dir /wheels -r requirements.lock

# ---- runtime stage: minimal, non-root
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    APP_ENV=production PORT=8000 SERVICE_ROLE=api
# Apply pending Debian security updates on every build: the base image lags behind fixed CVEs (Trivy gate in CI).
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends libpq5 tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home /app --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build /wheels /wheels
# pip is only needed to install the locked wheels; remove it so the runtime carries no installer (or its CVEs).
RUN pip install --no-index --find-links=/wheels /wheels/* && rm -rf /wheels \
    && python -m pip uninstall -y pip && rm -rf /usr/local/lib/python3.12/ensurepip
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app alembic ./alembic
COPY --chown=app:app app ./app
COPY --chown=app:app scripts ./scripts
COPY --chown=app:app evals ./evals
RUN chmod 0555 /app/scripts/docker-entrypoint.sh && install -d -o app -g app /app/var
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD ["sh", "-c", "[ \"${SERVICE_ROLE:-api}\" != api ] || python -c \"import os,urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/health/live' % os.environ.get('PORT', '8000'), timeout=2).status == 200 else 1)\""]
# The role (api | worker | migrate | celery-worker | celery-beat) comes from SERVICE_ROLE; see scripts/docker-entrypoint.sh.
# PORT is honoured (Railway, Cloud Run and Azure Container Apps inject it).
ENTRYPOINT ["/usr/bin/tini", "--", "/app/scripts/docker-entrypoint.sh"]
