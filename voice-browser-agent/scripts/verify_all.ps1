# Reproducible Local Verification Script (Phase 4.8)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "=== 1. Backend Offline Pytest Suite ==="
Push-Location "$Root\backend"
$env:MOCK_LLM = "1"
.venv\Scripts\python.exe -m pytest tests/ -q
Pop-Location

Write-Host "=== 2. Frontend Unit & Accessibility (axe-core) Tests ==="
Push-Location "$Root\frontend"
npx vitest run
npm run build
Pop-Location

Write-Host "=== 3. Package Extension ZIP ==="
Push-Location $Root
backend\.venv\Scripts\python.exe scripts\package_extension.py
Pop-Location

Write-Host "=== 4. Offline Extension E2E ==="
Push-Location $Root
backend\.venv\Scripts\python.exe e2e\test_extension_e2e.py --mode offline --skip-build
Pop-Location
