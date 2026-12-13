# One-click launcher for ArtemisView (Backend FastAPI + Frontend Vite)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$venvPython = Join-Path $backendDir ".venv\Scripts\python.exe"

Write-Host "Starting ArtemisView Backend (http://127.0.0.1:8000)..." -ForegroundColor Cyan
Start-Process -FilePath $venvPython -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory $backendDir

Write-Host "Starting ArtemisView Frontend (http://localhost:5173)..." -ForegroundColor Green
Start-Process -FilePath "npm.cmd" -ArgumentList "run dev" -WorkingDirectory $frontendDir

Start-Sleep -Seconds 2
Start-Process "http://localhost:5173"
