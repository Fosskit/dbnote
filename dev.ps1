param(
  [switch]$Web
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$frontendDir = Join-Path $root "frontend"
$venvPython = Join-Path $root ".venv\Scripts\python.exe"
$pythonExe = if (Test-Path $venvPython) { $venvPython } else { "python" }

$shellExe = (Get-Command pwsh.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1)
if (-not $shellExe) {
  $shellExe = (Get-Command powershell.exe -ErrorAction Stop | Select-Object -ExpandProperty Source -First 1)
}

# 1. Start Vite HMR dev server in a new terminal
Start-Process -FilePath $shellExe -ArgumentList @(
  "-NoExit",
  "-Command",
  "Set-Location '$frontendDir'; pnpm dev"
)

Start-Sleep -Seconds 2

# 2. Start Python backend (--reload) + Windows desktop shell (or browser-only with -Web)
if ($Web) {
  $backendCmd = "Set-Location '$root'; `$env:PYTHONPATH='$root\backend\src'; & '$pythonExe' -m uvicorn dbnote_api:app --host 127.0.0.1 --port 8787 --reload --reload-dir '$root\backend\src'"
} else {
  $backendCmd = "Set-Location '$root'; & '$pythonExe' desktop_win.py --dev"
}

Start-Process -FilePath $shellExe -ArgumentList @(
  "-NoExit",
  "-Command",
  $backendCmd
)
