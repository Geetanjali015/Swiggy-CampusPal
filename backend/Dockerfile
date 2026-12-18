# One image for the API and the ARQ worker; only the command differs.
#   API:     (default CMD) uvicorn, WEB_CONCURRENCY processes
#   worker:  arq app.worker.WorkerSettings
#   migrate: sh -c "python -m app.cli wait-db && python -m app.cli check-migrations && alembic upgrade head"
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000 \
    WEB_CONCURRENCY=2

# The git commit, reported by /readyz so a deploy can confirm the new release is live.
ARG RELEASE=dev
ENV RELEASE=${RELEASE}

WORKDIR /app
# /app/data: the only writable path (a SQLite file for smoke tests; production uses PostgreSQL)
RUN useradd --create-home --uid 10001 campal && mkdir -p /app/data && chown campal /app/data

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

USER campal
EXPOSE 8000

# Liveness only (no dependency checks): readiness is /readyz, used by the platform's load balancer.
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8000'), timeout=4)"

# --timeout-graceful-shutdown: on SIGTERM, stop accepting and let in-flight
# requests finish (Swiggy calls can take up to SWIGGY_HTTP_TIMEOUT_SECONDS).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WEB_CONCURRENCY} --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\" --timeout-graceful-shutdown 30 --timeout-keep-alive 10 --no-server-header"]
