@echo off
setlocal
echo ========================================================
echo   Setting up JobSpy India Job Discovery Tool (Windows)
echo ========================================================

python --version >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python 3.10+ from python.org and add it to PATH.
    pause
    exit /b 1
)

echo [1/3] Upgrading pip...
python -m pip install --upgrade pip

echo [2/3] Installing dependencies from requirements.txt...
python -m pip install -r requirements.txt

echo [3/3] Installing package in editable mode...
python -m pip install -e . --no-build-isolation

echo [4/4] Verifying core imports...
python -c "import flask, pypdf, yaml, pandas, pydantic, jobspy; print('Core dependencies verified.')"
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Dependency verification failed.
    pause
    exit /b 1
)

echo ========================================================
echo   Setup completed successfully!
echo   You can now run:
echo     python -m jobspy --discover
echo     or run.bat
echo ========================================================
pause

