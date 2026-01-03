# run.ps1
# One-click runner for Windows PowerShell
# Usage: Right-click -> Run with PowerShell (or execute: .\run.ps1)

$ErrorActionPreference = "Stop"

function Write-Info($msg) { Write-Host "[INFO] $msg" -ForegroundColor Cyan }
function Write-Warn($msg) { Write-Host "[WARN] $msg" -ForegroundColor Yellow }
function Write-Err($msg)  { Write-Host "[ERR ] $msg" -ForegroundColor Red }

# Ensure we're in project root (where this script resides)
$ROOT = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ROOT

Write-Info "Project root: $ROOT"

# Prefer stable versions; 3.14 is fallback
$preferred = @("3.13", "3.12", "3.11", "3.14")

# Find a workable python via py launcher
$pyExe = $null
foreach ($ver in $preferred) {
    try {
        $out = & py "-$ver" -V 2>$null
        if ($LASTEXITCODE -eq 0 -and $out -match "Python") {
            $pyExe = "py -$ver"
            Write-Info "Selected Python: $out"
            break
        }
    } catch { }
}

if (-not $pyExe) {
    Write-Err "No usable Python found via 'py'. Please install Python 3.11~3.13 (recommended)."
    Write-Err "Then reopen PowerShell and run again."
    exit 1
}

# Create venv if missing
if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Info "Creating venv: .venv"
    & $pyExe -m venv .venv
} else {
    Write-Info "Venv exists: .venv"
}

$venvPy = ".\.venv\Scripts\python.exe"

# Upgrade pip (safe)
Write-Info "Upgrading pip..."
& $venvPy -m pip install --upgrade pip

# Install requirements if file exists
if (Test-Path ".\requirements.txt") {
    Write-Info "Installing requirements.txt..."
    & $venvPy -m pip install -r requirements.txt
} else {
    Write-Warn "requirements.txt not found. Installing minimal deps..."
    & $venvPy -m pip install yfinance pandas numpy plotly jinja2 tqdm
}

# Run
Write-Info "Running main.py..."
& $venvPy ".\main.py"

Write-Info "Done."
Write-Info "Open: .\reports\index.html"
