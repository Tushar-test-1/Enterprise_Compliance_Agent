#!/usr/bin/env pwsh
# Starts local dev servers (backend + frontend with hot reload)
# Prerequisites: Python 3.12+, Node.js 18+, frontend/.env.local, backend/.env

param(
    [switch]$SkipBrowser
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent

# Check prerequisites
foreach ($cmd in @('python', 'node', 'npm')) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Host "[ERROR] $cmd not found" -ForegroundColor Red
        exit 1
    }
}
Write-Host "[OK] Prerequisites: python $(python --version), node $(node -v)" -ForegroundColor Green

# Install frontend deps if missing
$frontendPath = Join-Path $projectRoot "frontend"
$nodeModules = Join-Path $frontendPath "node_modules"
if (-not (Test-Path (Join-Path $nodeModules "@azure"))) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
    Push-Location $frontendPath
    npm install
    if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
    Pop-Location
}
Write-Host "[OK] Frontend dependencies" -ForegroundColor Green

# Install backend deps if missing
$backendPath = Join-Path $projectRoot "backend"
$venvPath = Join-Path $backendPath ".venv"
if (-not (Test-Path $venvPath)) {
    Write-Host "Creating backend virtual environment..." -ForegroundColor Cyan
    Push-Location $backendPath
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
    .\.venv\Scripts\python -m pip install --upgrade pip
    .\.venv\Scripts\pip install -e .
    if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
    Pop-Location
} else {
    Push-Location $backendPath
    .\.venv\Scripts\pip install -e . | Out-Null
    if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
    Pop-Location
}
Write-Host "[OK] Backend environment" -ForegroundColor Green

# Validate config
$envLocal = Join-Path $frontendPath ".env.local"
$backendEnv = Join-Path $backendPath ".env"
if (-not (Test-Path $envLocal) -or -not (Test-Path $backendEnv)) {
    Write-Host "[ERROR] frontend/.env.local or backend/.env not found. Run 'azd up' first." -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Configuration validated" -ForegroundColor Green

# Kill existing processes on our ports
foreach ($port in @(8080, 5173)) {
    if ($IsWindows) {
        $processIds = netstat -ano | Select-String ":$port\s.*LISTENING" | ForEach-Object {
            if ($_ -match '\s(\d+)\s*$') { [int]$Matches[1] }
        }
    } else {
        $processIds = lsof -i ":$port" -sTCP:LISTEN -t 2>$null | Where-Object { $_ -match '^\d+$' }
    }
    foreach ($processId in $processIds) {
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
        Write-Host "Stopped process $processId on port $port" -ForegroundColor Yellow
    }
}
Start-Sleep -Seconds 1

# Remove old jobs from this session if present
Get-Job -Name "eca-backend", "eca-frontend" -ErrorAction SilentlyContinue |
    Stop-Job -ErrorAction SilentlyContinue
Get-Job -Name "eca-backend", "eca-frontend" -ErrorAction SilentlyContinue |
    Remove-Job -ErrorAction SilentlyContinue

# Start servers
if ($IsWindows) {
    Start-Job -Name "eca-backend" -ScriptBlock {
        param($p)
        Set-Location $p
        .\.venv\Scripts\uvicorn app.main:app --reload --port 8080 2>&1
    } -ArgumentList $backendPath | Out-Null

    Start-Job -Name "eca-frontend" -ScriptBlock {
        param($p)
        Set-Location $p
        npm run dev 2>&1
    } -ArgumentList $frontendPath | Out-Null
} else {
    Start-Job -Name "eca-backend" -ScriptBlock {
        param($p)
        Set-Location $p
        ./.venv/bin/uvicorn app.main:app --reload --port 8080 2>&1
    } -ArgumentList $backendPath | Out-Null

    Start-Job -Name "eca-frontend" -ScriptBlock {
        param($p)
        Set-Location $p
        npm run dev 2>&1
    } -ArgumentList $frontendPath | Out-Null
}

Start-Sleep -Seconds 3
if (-not $SkipBrowser) {
    if ($IsWindows) { Start-Process "http://localhost:5173" }
    elseif ($IsMacOS) { open "http://localhost:5173" }
    elseif (Get-Command xdg-open -EA SilentlyContinue) { xdg-open "http://localhost:5173" }
}

Write-Host "`n[OK] Dev servers started" -ForegroundColor Green
Write-Host "  Frontend: http://localhost:5173" -ForegroundColor Cyan
Write-Host "  Backend:  http://localhost:8080" -ForegroundColor Cyan
Write-Host "`nJobs are running in this PowerShell session (including VS Code integrated terminal)." -ForegroundColor Gray
Write-Host "  View logs: Receive-Job -Name eca-backend,eca-frontend -Keep" -ForegroundColor Gray
Write-Host "  Stop jobs: Stop-Job -Name eca-backend,eca-frontend; Remove-Job -Name eca-backend,eca-frontend" -ForegroundColor Gray
