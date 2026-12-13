# One-time setup on a new Windows computer. Run from the ruano-simulator-v2 folder:
#   powershell -ExecutionPolicy Bypass -File tools\setup.ps1
# Needs Python 3.12 installed (python.org). Nothing else.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m ruano.preflight
