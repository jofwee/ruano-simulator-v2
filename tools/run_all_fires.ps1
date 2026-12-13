# Run every FDS fire file in data\fds-input that has not been run yet. Normally started by 3-RUN-FIRES.bat.
# data\fds-input\scenario-1.fds           -> data\fds\scenario-1
# data\fds-input\training\train\x.fds     -> data\fds\training\train\x
param([int]$Threads = 0)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
. .\tools\stay_awake.ps1
$py = ".\.venv\Scripts\python.exe"
& $py -m ruano.helper fires
if ($LASTEXITCODE -ne 0) { exit 1 }
$fireDir = Join-Path $root "data\fds-input"
$files = Get-ChildItem $fireDir -Recurse -Filter *.fds | Sort-Object FullName
$n = 0
foreach ($file in $files) {
    $n++
    $rel = $file.FullName.Substring($fireDir.Length + 1)
    $name = [IO.Path]::ChangeExtension($rel, $null).TrimEnd('.')
    $outFolder = Join-Path $root "data\fds\$name"
    if ((Test-Path $outFolder) -and (Get-ChildItem $outFolder -Filter *.sf -Recurse -ErrorAction SilentlyContinue)) {
        Write-Host "[$n of $($files.Count)] $name is already run, skipping."
        continue
    }
    Write-Host "[$n of $($files.Count)] running fire $name (this can take hours; keep this window open)"
    & (Join-Path $root "tools\run_fds.ps1") -InputFile ("data\fds-input\" + $rel) -Name $name -Threads $Threads
}
Write-Host "All fire files done."
