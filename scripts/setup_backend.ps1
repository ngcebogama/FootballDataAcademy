# Creates the backend virtual environment and installs dependencies.
# Usage: pwsh -File scripts/setup_backend.ps1
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$venv = Join-Path $backend ".venv"
$log = Join-Path $backend "setup.log"

$python = "C:\Users\ngceb\AppData\Local\Programs\Python\Python312\python.exe"
if (-not (Test-Path $python)) {
    $python = (Get-Command python -ErrorAction SilentlyContinue).Source
}
if (-not $python) { throw "Python 3.12 was not found." }

"Using python: $python" | Out-File -FilePath $log -Encoding utf8
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    & $python -m venv $venv 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
}

$venvPython = Join-Path $venv "Scripts\python.exe"
& $venvPython -m pip install --upgrade pip 2>&1 | Out-File -FilePath $log -Append -Encoding utf8

$packages = @(
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "sqlalchemy>=2.0.30",
    "alembic>=1.13",
    "pydantic>=2.8",
    "pydantic-settings>=2.4",
    "PyJWT>=2.9",
    "bcrypt>=4.2",
    "email-validator>=2.2",
    "python-multipart>=0.0.9",
    "httpx>=0.27",
    "pandas>=2.2",
    "psycopg[binary]>=3.2",
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "pytest-cov>=5.0",
    "ruff>=0.6"
)
& $venvPython -m pip install @packages 2>&1 | Out-File -FilePath $log -Append -Encoding utf8

& $venvPython -m pip freeze 2>&1 | Out-File -FilePath (Join-Path $backend "requirements.lock.txt") -Encoding utf8
"SETUP_COMPLETE" | Out-File -FilePath $log -Append -Encoding utf8
