# Register hourly GA4 synchronization task in Windows Task Scheduler
$Dir = "C:\Projects\BlueSeasFishing-Website\blueseasfishing\unified-control-room"
$ScriptPath = Join-Path $Dir "sync-ga4.py"
$LogDir = Join-Path $Dir "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogPath = Join-Path $LogDir "sync-ga4.log"

# Use pythonw.exe (GUI subsystem) + run-hidden.py so Task Scheduler never opens
# or flashes a black Command Prompt window on the desktop, while still appending
# stdout/stderr to sync-ga4.log and preserving the exit code.
$Python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $Python) { throw "python.exe not found in PATH. Install Python or edit this script with its full path." }
if (-not (Test-Path $Python)) { throw "Python not found at $Python" }
$PythonW = Join-Path (Split-Path $Python -Parent) "pythonw.exe"
if (-not (Test-Path $PythonW)) { throw "pythonw.exe not found at $PythonW" }
$HiddenRunner = Join-Path $Dir "run-hidden.py"
if (-not (Test-Path $HiddenRunner)) { throw "run-hidden.py not found at $HiddenRunner" }

$Action = New-ScheduledTaskAction -Execute $PythonW `
    -Argument "`"$HiddenRunner`" --cwd `"$Dir`" --log `"$LogPath`" -- `"$Python`" `"$ScriptPath`"" `
    -WorkingDirectory $Dir
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Hours 1)
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName "TrafficControlRoom-GA4Sync" -Action $Action -Trigger $Trigger `
    -Settings $Settings -Description "Syncs GA4 analytics hourly to control.blueseasfishing.com" -Force | Out-Null

$Info = Get-ScheduledTaskInfo -TaskName "TrafficControlRoom-GA4Sync"
Write-Host "Hourly GA4 sync registered." -ForegroundColor Green
Write-Host "  python : $Python"
Write-Host "  script : $ScriptPath"
Write-Host "  log    : $LogPath"
Write-Host "  next   : $($Info.NextRunTime)"
