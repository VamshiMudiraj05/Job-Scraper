@echo off
setlocal
echo ========================================================
echo   Launching JobSpy India Discovery (Hyderabad Default)
echo ========================================================

if "%~1"=="" (
    python -m jobspy --discover
) else (
    python -m jobspy %*
)

