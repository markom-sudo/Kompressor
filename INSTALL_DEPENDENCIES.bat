@echo off
cd /d "%~dp0"
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Instalasi gagal. Pastikan Python 3.10 atau lebih baru sudah terpasang dan opsi Add Python to PATH aktif.
  pause
  exit /b 1
)
echo.
echo Instalasi selesai. Jalankan RUN_APP.bat.
pause
