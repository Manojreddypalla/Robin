# Robin 3.0 CLI launcher
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = Join-Path $Root "venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
& $Py (Join-Path $Root "cli\robin_cli.py") @args
