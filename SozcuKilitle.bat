@echo off
rem ============================================================
rem  Surucu Kilidi - baslatici
rem  Varsa SurucuKilidi.exe'yi, yoksa Python scriptini acar.
rem  Program kendisi yonetici yetkisi ister (UAC penceresi).
rem ============================================================
setlocal
cd /d "%~dp0"

if exist "%~dp0SurucuKilidi.exe" (
    start "" "%~dp0SurucuKilidi.exe"
    exit /b
)

net session >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0driver_lock.py"
    exit /b
)

where python >nul 2>nul
if not errorlevel 1 (
    start "" python "%~dp0driver_lock.py"
    exit /b
)

echo Python bulunamadi. https://www.python.org/downloads/ adresinden kur ve tekrar dene.
pause
