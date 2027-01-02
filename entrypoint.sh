#!/bin/sh
set -e

if [ -n "$DATABASE_URL" ]; then
  echo "Waiting for PostgreSQL..."
  python - <<'PY'
import os, time, sys
import psycopg

db_url = os.environ["DATABASE_URL"]
for i in range(30):
    try:
        with psycopg.connect(db_url, connect_timeout=3) as conn:
            print("PostgreSQL is ready.")
            sys.exit(0)
    except Exception as exc:
        print(f"Waiting for DB ({i+1}/30): {exc}")
        time.sleep(2)
sys.exit(1)
PY
fi

if [ "$RUN_MIGRATIONS" = "1" ]; then
  echo "Running migrations..."
  python manage.py migrate --noinput
fi

if [ "$RUN_COLLECTSTATIC" = "1" ]; then
  echo "Building Tailwind CSS & collecting static files..."
  if [ -f /app/static/src/input.css ] && command -v tailwindcss >/dev/null 2>&1; then
    tailwindcss -i /app/static/src/input.css -o /app/static/css/app.css --minify || true
  fi
  python manage.py collectstatic --noinput --clear --ignore src
fi

exec "$@"
