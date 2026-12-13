# Run the 60 study trials, several at a time, and resume if it is stopped. Normally started by 4-RUN-STUDY.bat.
#   powershell -ExecutionPolicy Bypass -File tools\run_study.ps1 [-Workers N] [-Checkpoint path] [-Out runs\study]
# Safe to run again: finished trials are skipped. Stop it any time by closing the window.
param([int]$Workers = 0, [string]$Checkpoint = "runs\checkpoints\final", [string]$Out = "runs\study", [switch]$NoPositions)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
. .\tools\stay_awake.ps1
$py = ".\.venv\Scripts\python.exe"
& $py -m ruano.helper ready
if ($LASTEXITCODE -ne 0) { exit 1 }
if ($Workers -le 0) { $Workers = [int](& $py -m ruano.helper workers) }
Write-Host "Starting $Workers runs at the same time. Keep this window open. Closing it stops the runs (you can start again later)."
New-Item -ItemType Directory -Force $Out | Out-Null
$jobs = @()
foreach ($w in 0..($Workers - 1)) {
    $workerArgs = @("-m", "ruano.study", "all", "--worker", $w, "--workers", $Workers, "--out", $Out, "--checkpoint", $Checkpoint)
    if (-not $NoPositions) { $workerArgs += "--traces" }      # the paper asks for a recording of each run (p. 63)
    $jobs += Start-Process $py -ArgumentList $workerArgs -NoNewWindow -PassThru -RedirectStandardOutput "$Out-worker$w.log" -RedirectStandardError "$Out-worker$w.err.log"
}
while ($jobs | Where-Object { -not $_.HasExited }) {
    Start-Sleep -Seconds 120
    & $py -m ruano.study merge --out $Out | Out-Null
    & $py -m ruano.helper progress
}
& $py -m ruano.study merge --out $Out
& $py -m ruano.analysis "$Out\trials.csv" | Out-Null
& $py -m ruano.helper progress
Write-Host "Finished. Now run 5-SHOW-RESULTS.bat, then zip the 'runs' folder and send it back."
