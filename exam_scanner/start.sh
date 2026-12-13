#!/usr/bin/env bash
# Linux/macOS: bitta buyruq bilan ishga tushirish.
set -e
cd "$(dirname "$0")"
command -v docker >/dev/null || { echo "Docker o'rnatilmagan"; exit 1; }
if [ ! -f .env ]; then
  read -rp "1) BOT TOKEN: " TOKEN
  read -rp "2) Admin Telegram ID (vergul bilan): " ADMINS
  PASS=$(head -c16 /dev/urandom | od -An -tx1 | tr -d ' \n')
  JWT=$(head -c32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  cat > .env <<EOT
BOT_TOKEN=$TOKEN
ADMIN_TELEGRAM_IDS=${ADMINS// /}
JWT_SECRET=$JWT
POSTGRES_USER=exam
POSTGRES_PASSWORD=$PASS
POSTGRES_DB=exam_scanner
DATABASE_URL=postgresql+asyncpg://exam:$PASS@db:5432/exam_scanner
REDIS_URL=redis://redis:6379/0
WEBAPP_URL=
TUNNEL_METRICS_URL=http://tunnel:2000
EOT
fi
docker compose up -d --build
echo "TAYYOR: Telegramda botni oching va /start ni bosing (bot faqat adminlar uchun)."
