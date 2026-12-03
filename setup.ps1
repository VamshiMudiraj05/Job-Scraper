# PowerShell Setup Script for JobSpy India
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "  Setting up JobSpy India Job Discovery Tool (Windows)  " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

try {
    $pyVer = python --version
    Write-Host "[INFO] Detected $pyVer" -ForegroundColor Green
} catch {
    Write-Host "[ERROR] Python is not installed or not in PATH." -ForegroundColor Red
    Write-Host "Please install Python 3.10+ from python.org and add it to PATH."
    exit 1
}

Write-Host "[1/3] Upgrading pip..." -ForegroundColor Yellow
python -m pip install --upgrade pip

Write-Host "[2/3] Installing dependencies from requirements.txt..." -ForegroundColor Yellow
python -m pip install -r requirements.txt

Write-Host "[3/3] Installing package in editable mode..." -ForegroundColor Yellow
python -m pip install -e . --no-build-isolation

Write-Host "[4/4] Verifying core imports..." -ForegroundColor Yellow
python -c "import flask, pypdf, yaml, pandas, pydantic, jobspy; print('Core dependencies verified.')"
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Dependency verification failed." -ForegroundColor Red
    exit 1
}

Write-Host "========================================================" -ForegroundColor Green
Write-Host "  Setup completed successfully!" -ForegroundColor Green
Write-Host "  Try running: python -m jobspy --help" -ForegroundColor Green
Write-Host "  Or execute: .\run.ps1" -ForegroundColor Green
Write-Host "========================================================" -ForegroundColor Green

