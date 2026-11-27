# Publishes lunitiAI to GitHub: a public repository plus a v1.0.0 release with the Windows download.
# Run after signing in with:  gh auth login
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$gh = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\GitHub.cli_Microsoft.Winget.Source_8wekyb3d8bbwe\bin\gh.exe"
if (-not (Test-Path $gh)) { $gh = "gh" }
& $gh auth status | Out-Null
if (-not (Test-Path release\lunitiAI-windows.zip)) { throw "release\lunitiAI-windows.zip is missing: run build.ps1 first." }

& $gh repo create lunitiai --public --source . --remote origin --push `
  --description "AI helper that automates repetitive work on Windows: plain-language recipes, permissions, undo, approvals."

$notes = @"
**lunitiAI draft one for Windows 10/11.**

1. Download **lunitiAI-windows.zip** below and unzip it.
2. Double-click **lunitiAI.exe** (if Windows warns you, choose *More info* then *Run anyway*; the app isn't code-signed yet).
3. In *Access & settings*, connect an AI service with your own key (Groq and OpenRouter have free accounts), then add the folders and websites lunitiAI may use.

Includes: background automations with Stop/Stop everything, folder permissions, file sorting with undo, schedules and folder watching, reading web pages, change checks, and form filling that always asks first.
"@
& $gh release create v1.0.0 release\lunitiAI-windows.zip --title "lunitiAI draft one" --notes $notes

$repo = & $gh repo view --json url -q .url
Write-Host "`nRepository: $repo" -ForegroundColor Green
Write-Host "Download:   $repo/releases/latest" -ForegroundColor Green
