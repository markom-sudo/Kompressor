@echo off
cd /d "%~dp0"
echo ===== Membuat EXE Document Image Compressor =====
echo (Hanya perlu dijalankan di 1 PC yang punya Python. Hasilnya bisa dipakai di PC tanpa Python.)
echo.
py -m pip install --upgrade pip
py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail
py -m PyInstaller --noconfirm --clean --windowed --name DocumentImageCompressor --icon Kompresor.ico --add-data "Kompresor.ico;." --add-data "logo_push.png;." --collect-all customtkinter --collect-all pymupdf --collect-all tkinterdnd2 --exclude-module numpy --exclude-module scipy --exclude-module pandas --exclude-module matplotlib --exclude-module tensorflow --exclude-module torch --exclude-module onnxruntime --exclude-module IPython --exclude-module pytest --exclude-module unittest --exclude-module pydoc --exclude-module sqlite3 --exclude-module lib2to3 --hidden-import pdf_editor --hidden-import theme Document_Image_Compressor.pyw
if errorlevel 1 goto fail
powershell -NoProfile -Command "Compress-Archive -Path 'dist\DocumentImageCompressor' -DestinationPath 'dist\DocumentImageCompressor_portable.zip' -Force"
echo.
echo SELESAI.
echo  - Folder siap pakai : dist\DocumentImageCompressor\DocumentImageCompressor.exe
echo  - ZIP untuk dibagikan: dist\DocumentImageCompressor_portable.zip
echo Salin ZIP ke PC lain, ekstrak, lalu jalankan DocumentImageCompressor.exe (tanpa Python).
pause
exit /b 0
:fail
echo.
echo Build gagal. Pastikan Python 3.10+ terpasang dan "Add Python to PATH" aktif.
pause
exit /b 1
