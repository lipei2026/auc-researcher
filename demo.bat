@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    python -m auc_researcher --replay examples/classroom/trace.json
) else (
    py -3 -m auc_researcher --replay examples/classroom/trace.json
)
if errorlevel 1 (
    echo Replay failed. Please check Python 3.10+ and the message above.
    pause
    exit /b 1
)
start "" "runs\replay\index.html"
