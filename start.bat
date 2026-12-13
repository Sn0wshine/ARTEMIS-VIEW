@echo off
title ArtemisView Launcher
cd /d "%~dp0"

echo [1/2] Demarrage du Backend FastAPI (http://127.0.0.1:8000)...
start "ArtemisView Backend" cmd /k "cd /d "%~dp0backend" && "%~dp0backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

echo [2/2] Demarrage du Frontend Vite (http://localhost:5173)...
start "ArtemisView Frontend" cmd /k "cd /d "%~dp0frontend" && npm.cmd run dev"

timeout /t 3 /nobreak >nul
start "" "http://localhost:5173"
