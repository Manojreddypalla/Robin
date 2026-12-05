$ErrorActionPreference = 'Stop'
$pidFile = Join-Path (Split-Path -Parent $PSScriptRoot) 'data\run\processes.json'
if (Test-Path -LiteralPath $pidFile) {
    foreach ($record in (Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json)) {
        $owned = Get-Process -Id $record.id -ErrorAction SilentlyContinue
        if ($owned -and $owned.StartTime.ToUniversalTime() -eq ([datetimeoffset]$record.started).UtcDateTime) {
            Stop-Process -Id $owned.Id
        }
    }
    Remove-Item -LiteralPath $pidFile
}
Write-Output 'Stopped recorded rebuild processes. PostgreSQL and its volume are retained.'
