@echo off
rem Daily traffic digest: syncs GA4, emails per-site totals and the last 24h of
rem spike alerts. Scheduled by TrafficControlRoom-DailyDigest.
cd /d "%~dp0"
echo ==== %DATE% %TIME% ==== >> digest.log
python sync-ga4.py --digest >> digest.log 2>&1
exit /b %ERRORLEVEL%
