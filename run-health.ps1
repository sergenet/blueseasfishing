# run-health.ps1 - weekly newsletter watchdog wrapper for Task Scheduler.
#
# Kept separate from health-check.py so the task only has to launch one file and
# the output always lands in logs\health-YYYY-MM.log. Exit code is passed
# through: 0 = healthy, 1 = a problem was found and an alert email was sent
# (Task Scheduler then shows "Last Run Failed", which is the point).
#
# NOTE: keep this file ASCII-only (PS 5.1 misparses UTF-8 punctuation w/o BOM).

$ErrorActionPreference = 'Stop'
$root = 'C:\blueseasfishing'
$stamp = (Get-Date).ToString('yyyy-MM')
New-Item -ItemType Directory -Force -Path (Join-Path $root 'logs') | Out-Null
$log = Join-Path $root "logs\health-$stamp.log"

Start-Transcript -Path $log -Append | Out-Null
try {
  Write-Host "=== Blue Seas newsletter health check - $(Get-Date -Format 'yyyy-MM-dd HH:mm') ==="
  Push-Location $root
  try {
    python health-check.py
    $code = $LASTEXITCODE
  } finally { Pop-Location }
  exit $code
} catch {
  Write-Host "HEALTH CHECK FAILED: $_"
  exit 1
} finally {
  Stop-Transcript | Out-Null
}
