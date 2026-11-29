# Robin 3.0 — Start Backend (FastAPI) and Frontend (Vite) on Windows
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$PidDir = Join-Path $Root "data\pids"
New-Item -ItemType Directory -Force -Path $PidDir | Out-Null

$PythonExe = Join-Path $Root "venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

Write-Host "Starting Robin 3.0 Backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $PythonExe `
    -ArgumentList "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $Root `
    -PassThru -WindowStyle Hidden
$BackendProc.Id | Set-Content (Join-Path $PidDir "backend.pid")

Write-Host "Starting Robin 3.0 Frontend on http://127.0.0.1:5173 ..." -ForegroundColor Cyan
$FrontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173", "--strictPort" `
    -WorkingDirectory (Join-Path $Root "frontend") `
    -PassThru -WindowStyle Hidden
$FrontendProc.Id | Set-Content (Join-Path $PidDir "frontend.pid")

Write-Host ""
Write-Host "Robin 3.0 is starting:" -ForegroundColor Green
Write-Host "  Frontend UI : http://127.0.0.1:5173"
Write-Host "  Backend API : http://127.0.0.1:8000/docs"
Write-Host "  Stop command: .\stop.ps1"
