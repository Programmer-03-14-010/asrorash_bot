#!/usr/bin/env bash
# PostgreSQL + yuklangan rasmlar/eksportlar zaxira nusxasi. Cron: 0 3 * * *  /path/scripts/backup.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
TS=$(date +%Y%m%d_%H%M%S)
set -a; . ./.env; set +a
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > "backups/db_${TS}.dump"
docker compose run --rm --no-deps -T -v "$PWD/backups:/backups" api tar -czf "/backups/storage_${TS}.tar.gz" -C /app storage
# 14 kundan eskisini o'chirish
find backups -type f -mtime +14 -delete
echo "OK: backups/db_${TS}.dump, backups/storage_${TS}.tar.gz"
