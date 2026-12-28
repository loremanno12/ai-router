@echo off
setlocal
cd /d "%~dp0"
rem Deploy manuale: Compose in primo piano, senza aprire il browser.
docker compose up --build
if errorlevel 1 pause
