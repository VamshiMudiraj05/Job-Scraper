# PowerShell Launcher for JobSpy India
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ArgsList
)

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "   Launching JobSpy India (Hyderabad Default)           " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

if ($ArgsList.Count -eq 0) {
    python -m jobspy --discover
} else {
    python -m jobspy $ArgsList
}

