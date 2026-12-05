$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path -LiteralPath '.env.rebuild')) { throw 'Create .env.rebuild from configs/rebuild.env.example first.' }
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements-rebuild.lock
if ($LASTEXITCODE -ne 0) { throw 'Python installation failed.' }
Push-Location apps\web
try { npm ci; if ($LASTEXITCODE -ne 0) { throw 'Frontend installation failed.' } } finally { Pop-Location }
