#!/usr/bin/env bash
# Tiklash: ./scripts/restore.sh backups/db_YYYYmmdd_HHMMSS.dump   (DIQQAT: joriy bazani ustiga yozadi!)
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# -eq 1 ] || { echo "foydalanish: $0 <dump fayli>"; exit 1; }
set -a; . ./.env; set +a
read -r -p "Baza '$POSTGRES_DB' butunlay almashtiriladi. Davom etasizmi? (yes): " ok
[ "$ok" = "yes" ] || exit 1
docker compose stop api worker bot
docker compose exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists < "$1"
docker compose start api worker bot
echo "Tiklandi."
