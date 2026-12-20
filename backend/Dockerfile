# Back end of the Travel Planner web app.
# Build from the repository root (the image needs classes/, utils/ and config.yaml from there):
#   docker build -f backend/Dockerfile -t travel-planner-backend .
# GitHub Actions builds it the same way (.github/workflows/backend.yml) and pushes it to GHCR.
FROM python:3.13-slim

# deploy/deploy.sh removes old images of the back end on the server by this label
LABEL app.travel-planner.component="backend"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production

WORKDIR /srv

# Dependencies first, so a code change does not reinstall them. requirements.txt is the lock: every package pinned
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# Shared code of the agents repository, then the API
COPY config.yaml ./config.yaml
COPY classes ./classes
COPY utils ./utils
COPY backend/app ./backend/app

RUN useradd --create-home --uid 10001 appuser && chown -R appuser /srv
USER appuser
WORKDIR /srv/backend

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=4).status == 200 else 1)"

# One worker: the open conversations live in this process (see app/services/conversation_manager.py)
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "25"]
