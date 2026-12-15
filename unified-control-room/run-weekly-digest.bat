@echo off
rem Weekly traffic comparison against the previous 7 days. Scheduled by
rem TrafficControlRoom-WeeklyDigest.
cd /d "%~dp0"
echo ==== %DATE% %TIME% ==== >> weekly-digest.log
python sync-ga4.py --weekly >> weekly-digest.log 2>&1
exit /b %ERRORLEVEL%
