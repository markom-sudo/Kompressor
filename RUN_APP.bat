@echo off
cd /d "%~dp0"
py Document_Image_Compressor.pyw
if errorlevel 1 (
  echo.
  echo Aplikasi berhenti karena error. Salin pesan error di atas untuk diperiksa.
  pause
)
