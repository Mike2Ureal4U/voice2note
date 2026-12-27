$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot ".venv\Scripts\python.exe"))) { throw "Run .\setup.ps1 first to create this project's environment." }
Set-Location -LiteralPath $PSScriptRoot
& (Join-Path $PSScriptRoot ".venv\Scripts\python.exe") ".\watch_intake.py"



