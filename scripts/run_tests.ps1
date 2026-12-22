# Runs the backend test suite and writes the output to backend/pytest.log.
# Usage: pwsh -File scripts/run_tests.ps1 [pytest args]
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$log = Join-Path $backend "pytest.log"
Set-Location $backend
$argsList = @("-u", "-m", "pytest", "-q") + $args
& (Join-Path $backend ".venv\Scripts\python.exe") @argsList *> $log
"EXIT_CODE=$LASTEXITCODE" | Out-File -FilePath $log -Append -Encoding utf8
