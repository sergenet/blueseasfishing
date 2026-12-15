# register-health-task.ps1 - (re)registers the weekly newsletter watchdog.
#
# Monday 07:30, before the Monday content work, and it catches up if the machine
# was asleep (StartWhenAvailable) because a missed relay-auth failure is exactly
# the kind of thing that should not wait a week.
#
# Run once: powershell -NoProfile -ExecutionPolicy Bypass -File register-health-task.ps1

$ErrorActionPreference = 'Stop'
$taskName = 'BlueSeas Newsletter Health'
$taskXml = Join-Path $env:TEMP 'bsf-health-task.xml'

$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { $pyw = 'C:\Users\Serge\AppData\Local\Programs\Python\Python311\pythonw.exe' }
$runner = 'C:\Projects\BlueSeasFishing-Website\blueseasfishing\unified-control-room\run-hidden.py'
$tr = "`"$pyw`" `"$runner`" -- powershell.exe -WindowStyle Hidden -NoProfile -ExecutionPolicy Bypass -File `"C:\blueseasfishing\run-health.ps1`""
schtasks /Create /TN $taskName /TR $tr /SC WEEKLY /D MON /ST 07:30 /F | Out-Null
if ($LASTEXITCODE -ne 0) { throw "schtasks create failed" }

# Round-trip the XML to enable StartWhenAvailable (works on all Windows builds).
schtasks /Query /TN $taskName /XML | Out-File -FilePath $taskXml -Encoding Unicode
$xml = Get-Content $taskXml -Raw
if ($xml -notmatch '<StartWhenAvailable>') {
  $xml = $xml -replace '<Settings>', "<Settings>`n    <StartWhenAvailable>true</StartWhenAvailable>"
  Set-Content -Path $taskXml -Value $xml -Encoding Unicode
}
schtasks /Create /TN $taskName /XML $taskXml /F | Out-Null
if ($LASTEXITCODE -ne 0) { throw "schtasks re-import failed" }
Remove-Item $taskXml -ErrorAction SilentlyContinue

Write-Host 'Registered: BlueSeas Newsletter Health - weekly on Monday 07:30, catches up if missed.'
