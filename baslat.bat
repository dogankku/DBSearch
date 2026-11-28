@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === DBSearch baslatiliyor ===

where python >nul 2>nul
if errorlevel 1 (
  echo [HATA] Python bulunamadi. https://www.python.org/downloads/ adresinden kurun.
  echo Kurulumda "Add python.exe to PATH" kutusunu isaretlemeyi unutmayin.
  pause
  exit /b 1
)

if not exist .venv (
  echo Sanal ortam olusturuluyor...
  python -m venv .venv
)
call .venv\Scripts\activate.bat

echo Gerekli paketler yukleniyor (ilk seferde birkac dakika surebilir)...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo [HATA] Paketler yuklenemedi. Yukaridaki hata mesajini kopyalayip gonderin.
  pause
  exit /b 1
)

if not exist .env copy .env.example .env >nul

echo Tarama iscisi ayri pencerede aciliyor...
start "DBSearch Worker" cmd /k ".venv\Scripts\python.exe -m app.worker"

echo Panel aciliyor: http://localhost:8000
start "" http://localhost:8000
python -m uvicorn app.main:app --port 8000
pause
