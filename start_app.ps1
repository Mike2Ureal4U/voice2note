$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot ".venv\Scripts\python.exe"))) { throw "Run .\setup.ps1 first to create this project's environment." }
$python = (Join-Path $PSScriptRoot ".venv\Scripts\python.exe")
Set-Location $PSScriptRoot
& $python -m uvicorn app:app --host 127.0.0.1 --port 8765
