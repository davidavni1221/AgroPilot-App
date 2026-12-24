#!/usr/bin/env bash
# Brings the AgroPilot stack up on this EC2 instance with Docker Compose.
#
# The deploy job in .github/workflows/ci.yaml copies compose.yaml and this script here, then runs it.
# The instance needs no code: the images come from Docker Hub.
# Every step works on a clean instance and on one that was already deployed many times.
set -euo pipefail

: "${POSTGRES_PASSWORD:?must be set}" "${DOCKERHUB_USER:?must be set}" "${IMAGE_TAG:?must be set}"
cd "$(dirname "$0")/.."   # the folder of compose.yaml

# 1. Docker and Compose: install only what is missing.
if ! docker compose version >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y docker.io docker-compose-v2
fi

# 2. .env files: written from scratch on every run, readable only by this user.
umask 077
mkdir -p services/registry-service services/weather-service services/planner-service

cat > .env <<ENV
POSTGRES_PASSWORD='$POSTGRES_PASSWORD'
DOCKERHUB_USER=$DOCKERHUB_USER
IMAGE_TAG=$IMAGE_TAG
ENV

cat > services/registry-service/.env <<ENV
AWS_S3_BUCKET=david-agropilot-photos
AWS_REGION=eu-north-1
ENV

cat > services/weather-service/.env <<ENV
PROVIDER_BASE_URL=https://api.open-meteo.com/v1/forecast
PROVIDER_API_KEY=
PROVIDER_TIMEOUT_SECONDS=5
PROVIDER_RETRIES=2
FORECAST_FRESH_SECONDS=10800
FORECAST_MAX_STALE_SECONDS=86400
RETRY_AFTER_SECONDS=60
ENV

cat > services/planner-service/.env <<ENV
REGISTRY_TIMEOUT_SECONDS=3
WEATHER_TIMEOUT_SECONDS=20
ENV

# 3. Pull before anything stops: a missing image fails here, while the old version still runs.
sudo docker compose pull --quiet

# 4. Start. --wait fails when a service crashes or never becomes healthy, and that turns the job red.
if ! sudo docker compose up -d --wait --wait-timeout 120; then
  sudo docker compose ps -a
  sudo docker compose logs --tail 50
  exit 1
fi

# 5. Seed only an empty database (seeding drops the tables).
if [ -z "$(sudo docker compose exec -T db psql -U registry -d registry -tAc "SELECT to_regclass('public.plots')")" ]; then
  sudo docker compose exec -T registry python seed_postgres.py
fi
# Tables added to tables.py after the first seed. Existing tables and their rows are left alone.
sudo docker compose exec -T registry python -c \
  "import database, tables; from sqlalchemy import create_engine; tables.metadata.create_all(create_engine(database.driver_url(database.database_url())))"

# 6. Every deploy pulls new images. Remove the ones no container uses, or the disk fills up.
sudo docker image prune -af
