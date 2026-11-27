# lunitiAI: one-command start (Windows PowerShell)
# Usage:  powershell -ExecutionPolicy Bypass -File .\start.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

if (-not (Test-Path "$root\.env")) {
    Copy-Item "$root\.env.example" "$root\.env"
    Write-Host "Created .env. Put your AI key after LUNITI_AI_API_KEY= and run this again." -ForegroundColor Yellow
}

Write-Host "Checking the engine's requirements..." -ForegroundColor Cyan
python -m pip install -q -r "$root\requirements.txt"

if (-not (Test-Path "$root\ui\node_modules")) {
    Write-Host "Installing the interface (first run only)..." -ForegroundColor Cyan
    Push-Location "$root\ui"; npm install; Pop-Location
}
Write-Host "Building the interface..." -ForegroundColor Cyan
Push-Location "$root\ui"; npm run build; Pop-Location

Write-Host "`nlunitiAI is running at http://localhost:8100  (Ctrl+C to stop)`n" -ForegroundColor Green
Start-Process "http://localhost:8100"
Push-Location $root
try { python -m uvicorn agent.main:app --host 127.0.0.1 --port 8100 } finally { Pop-Location }
