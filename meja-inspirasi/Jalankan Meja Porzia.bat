@echo off
cd /d "%~dp0"
title Meja Inspirasi Porzia
where python >nul 2>nul
if errorlevel 1 (
  echo Python belum terpasang di laptop ini. Hubungi Claude untuk panduan.
  pause
  exit /b
)
python -c "import flask, requests, PIL, imageio_ffmpeg, waitress" >nul 2>nul
if errorlevel 1 del "data\.terpasang" >nul 2>nul
if not exist "data\.terpasang" (
  echo Menyiapkan aplikasi untuk pertama kali, mohon tunggu 1-2 menit...
  python -m pip install --quiet --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo Gagal menyiapkan. Pastikan laptop tersambung internet, lalu coba lagi.
    pause
    exit /b
  )
  if not exist data mkdir data
  echo ok> "data\.terpasang"
)
python app.py --brand porzia
echo.
echo Aplikasi berhenti. Tekan tombol apa saja untuk menutup jendela ini.
pause >nul
