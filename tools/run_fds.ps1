# Run one FDS fire. The input file is written by the team and reviewed (plan.md section 8).
#   powershell -ExecutionPolicy Bypass -File tools\run_fds.ps1 -InputFile data\fds-input\scenario-1.fds -Name scenario-1
# The output goes to data\fds\<Name>, where `python -m ruano.study` looks for it.
param([Parameter(Mandatory = $true)][string]$InputFile, [Parameter(Mandatory = $true)][string]$Name, [int]$Threads = 0)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$fds = Join-Path $root "external\fds"
$env:PATH = "$fds;$fds\mpi;$env:PATH"
if ($Threads -gt 0) { $env:OMP_NUM_THREADS = $Threads }
$out = Join-Path $root "data\fds\$Name"
New-Item -ItemType Directory -Force $out | Out-Null
Copy-Item (Join-Path $root $InputFile) $out -Force
Set-Location $out
& "$fds\fds.exe" (Split-Path $InputFile -Leaf)
