# Register hourly GA4 synchronization task in Windows Task Scheduler
$Dir = "C:\Projects\BlueSeasFishing-Website\blueseasfishing\unified-control-room"
$ScriptPath = Join-Path $Dir "sync-ga4.py"
$LogDir = Join-Path $Dir "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogPath = Join-Path $LogDir "sync-ga4.log"

# Task Scheduler does not inherit the interactive shell's PATH. The task was
# registered as plain "python.exe", so every hourly run failed with 0x80070002
# (ERROR_FILE_NOT_FOUND) before Python started and the dashboard stopped
# updating. Pin the interpreter's absolute path at registration time instead.
$Python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $Python) { throw "python.exe not found in PATH. Install Python or edit this script with its full path." }
if (-not (Test-Path $Python)) { throw "Python not found at $Python" }

# cmd.exe performs the redirection, so each run appends its output to the log
# and a future failure is visible instead of silent.
$Action = New-ScheduledTaskAction -Execute "cmd.exe" `
    -Argument "/c `"`"$Python`" `"$ScriptPath`" >> `"$LogPath`" 2>&1`"" `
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
