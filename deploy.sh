#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"

if [ "${SKIP_GIT_SYNC:-0}" != "1" ]; then
  git fetch --prune origin main
  git reset --hard origin/main
fi

if [ ! -f ".env" ]; then
  echo "ERROR: .env file not found in $(pwd)"
  exit 1
fi

mkdir -p media

# Build web image first so celery_worker and celery_beat reuse local nusta-paisa:latest
docker compose -f docker-compose.yml -f docker-compose.prod.yml build
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --remove-orphans
docker image prune -f
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps

echo "nusta-paisa deployed successfully"
