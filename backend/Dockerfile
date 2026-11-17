# API image (PLAN 7.1): the FastAPI backend with the simulator and the demo seed.
#
# Build context is the repository root (docker-compose.yml sets it), because the image
# needs seed/ next to backend/, as in the repository (REPO_ROOT in app/core/config.py).
# The database and uploaded files live in /app/backend/data, a named volume in Compose.
FROM python:3.12.14-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# The API runs as this unprivileged user, never as root.
RUN groupadd --system --gid 10001 orrery \
    && useradd --system --uid 10001 --gid orrery --home-dir /app --no-create-home orrery

WORKDIR /app/backend

# Dependencies first: this layer is reused until requirements.txt changes.
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY seed/ /app/seed/
COPY backend/alembic.ini ./
COPY backend/alembic/ ./alembic/
COPY backend/simulator/ ./simulator/
COPY backend/app/ ./app/
COPY backend/docker-entrypoint.sh ./

# The data folder belongs to the app user, so a new named volume mounted here does too.
RUN mkdir -p data/uploads && chown -R orrery:orrery data

USER orrery
EXPOSE 8000

# Started with sh, so the script needs no executable flag (a zip unpacked on Windows
# loses it).
ENTRYPOINT ["sh", "/app/backend/docker-entrypoint.sh"]
