# .env faylini avtomatik yaratadi (faqat 2 ta narsa so'raladi). Mavjud .env ga TEGILMAYDI.
$ErrorActionPreference = "Stop"
$envFile = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
if (Test-Path $envFile) { Write-Host ".env mavjud - o'zgartirilmadi."; exit 0 }

Write-Host ""
Write-Host "=== Birinchi sozlash (faqat 2 ta savol) ===" -ForegroundColor Cyan
do { $token = (Read-Host "1) BotFather bergan BOT TOKEN").Trim() } until ($token -match '^\d+:[A-Za-z0-9_-]{20,}$')
do { $admins = (Read-Host "2) Admin Telegram ID (raqam; bir nechta bo'lsa vergul bilan). ID ni @userinfobot dan bilib oling").Trim() } until ($admins -match '^\d+(\s*,\s*\d+)*$')

function New-Secret([int]$bytes) {
  $b = New-Object 'byte[]' $bytes
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  ($b | ForEach-Object { $_.ToString("x2") }) -join ""
}
$dbPass = New-Secret 16
$jwt = New-Secret 32
$lines = @(
  "BOT_TOKEN=$token",
  "ADMIN_TELEGRAM_IDS=$($admins -replace '\s','')",
  "JWT_SECRET=$jwt",
  "POSTGRES_USER=exam",
  "POSTGRES_PASSWORD=$dbPass",
  "POSTGRES_DB=exam_scanner",
  "DATABASE_URL=postgresql+asyncpg://exam:$dbPass@db:5432/exam_scanner",
  "REDIS_URL=redis://redis:6379/0",
  "WEBAPP_URL=",
  "TUNNEL_METRICS_URL=http://tunnel:2000"
)
# BOM'siz UTF-8 (docker compose BOM'ni yoqtirmaydi)
[System.IO.File]::WriteAllLines($envFile, $lines, (New-Object System.Text.UTF8Encoding($false)))
Write-Host ".env yaratildi." -ForegroundColor Green
