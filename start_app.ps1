$ErrorActionPreference = "Stop"
$python = "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe"
Set-Location $PSScriptRoot
& $python -m uvicorn app:app --host 127.0.0.1 --port 8765
