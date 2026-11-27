# Builds lunitiAI for Windows: release\lunitiAI-windows.zip (no Python or Node needed to run it).
# Usage:  powershell -ExecutionPolicy Bypass -File .\build.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

Write-Host "1/4 Building the interface..." -ForegroundColor Cyan
Push-Location ui; if (-not (Test-Path node_modules)) { npm install }; npm run build; Pop-Location

Write-Host "2/4 Drawing the icon..." -ForegroundColor Cyan
python assets\make_icon.py

Write-Host "3/4 Packaging lunitiAI.exe..." -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean --name lunitiAI --onedir --console `
  --icon assets\lunitiai.ico `
  --add-data "ui\dist;ui\dist" `
  --collect-all playwright `
  --collect-submodules uvicorn --collect-submodules keyring --collect-submodules agent `
  --hidden-import keyring.backends.Windows `
  launcher.py

Write-Host "4/4 Zipping..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force release | Out-Null
Copy-Item docs\QUICKSTART.txt dist\lunitiAI\READ-ME-FIRST.txt -Force
$zip = "release\lunitiAI-windows.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path dist\lunitiAI -DestinationPath $zip -CompressionLevel Optimal
$mb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host "Done: $zip ($mb MB)" -ForegroundColor Green
