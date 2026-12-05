$ErrorActionPreference = 'Stop'
$rebuildRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $rebuildRoot
foreach ($servicePort in @(8001,5174)) {
    if (Get-NetTCPConnection -State Listen -LocalPort $servicePort -ErrorAction SilentlyContinue) { throw "Port $servicePort is occupied. Stop the rebuild explicitly before starting." }
}
docker compose --env-file .env.rebuild -f compose.rebuild.yml up -d --wait
if ($LASTEXITCODE -ne 0) { throw 'Database did not start.' }
& .\.venv\Scripts\alembic.exe upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Migration failed.' }
$runDir = Join-Path $rebuildRoot 'data\run'
New-Item -ItemType Directory -Force -Path $runDir | Out-Null
$processes = @()
try {
    $processes += Start-Process -FilePath '.\.venv\Scripts\python.exe' -ArgumentList '-m','uvicorn','robin.api:create_app','--factory','--host','127.0.0.1','--port','8001' -WorkingDirectory $rebuildRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput "$runDir\backend.log" -RedirectStandardError "$runDir\backend-error.log"
    $processes += Start-Process -FilePath 'node.exe' -ArgumentList 'node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5174','--strictPort' -WorkingDirectory "$rebuildRoot\apps\web" -WindowStyle Hidden -PassThru -RedirectStandardOutput "$runDir\frontend.log" -RedirectStandardError "$runDir\frontend-error.log"
    $processes | ForEach-Object { @{id=$_.Id;started=$_.StartTime.ToUniversalTime().ToString('o')} } | ConvertTo-Json | Set-Content "$runDir\processes.json"
} catch {
    $processes | Stop-Process -ErrorAction SilentlyContinue
    throw
}
Write-Output 'Robin rebuild: http://127.0.0.1:5174 · API: http://127.0.0.1:8001/docs'
