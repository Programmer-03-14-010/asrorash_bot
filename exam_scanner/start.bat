@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo ==== EXAM SCANNER: ishga tushirish ====

where docker >nul 2>nul
if errorlevel 1 (
  echo [XATO] Docker Desktop o'rnatilmagan yoki ishlamayapti. https://www.docker.com/products/docker-desktop
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\setup.ps1"
if errorlevel 1 ( echo [XATO] Sozlash bajarilmadi. & pause & exit /b 1 )

echo Ishga tushirilmoqda (birinchi marta bir necha daqiqa olishi mumkin)...
docker compose up -d --build
if errorlevel 1 ( echo [XATO] Docker ishga tushmadi. Docker Desktop ochiqligini tekshiring. & pause & exit /b 1 )

echo.
echo TAYYOR!  Telegramda botingizni oching va /start ni bosing.
echo  - Bot FAQAT adminlar uchun. Ilova tugmasi avtomatik paydo bo'ladi (bir necha soniya).
echo  - To'xtatish: stop.bat  ^|  Loglar: docker compose logs -f bot
pause
