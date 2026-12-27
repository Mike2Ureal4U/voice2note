# Run once from PowerShell; rerun to restore this project's dependencies.
param([string]$Python = (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"))
$ErrorActionPreference = "Stop"
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    & $Python -m venv (Join-Path $PSScriptRoot ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Could not create the project environment." }
}
& $venvPython -m pip install -r (Join-Path $PSScriptRoot "requirements-lock.txt")
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
Write-Host "Ready: $venvPython"
