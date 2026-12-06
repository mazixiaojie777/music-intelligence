param(
  [ValidateRange(1024, 65535)][int]$WebPort = 5173,
  [ValidateRange(1024, 65535)][int]$ApiPort = 8000
)

$ErrorActionPreference = 'Stop'
if ($WebPort -eq $ApiPort) { throw 'Choose different web and API ports.' }
$projectPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonBinary = Join-Path $projectPath '.venv/Scripts/python.exe'
$frontendPath = Join-Path $projectPath 'frontend'
if (-not (Test-Path -LiteralPath $pythonBinary)) {
  throw 'Create the project .venv and install backend/requirements-dev.txt as described in README.md.'
}
if (-not (Test-Path -LiteralPath (Join-Path $frontendPath 'node_modules/vite'))) {
  throw 'Run npm ci in frontend before starting the local development services.'
}

$logsPath = Join-Path $projectPath '.runtime'
New-Item -Type Directory -Path $logsPath -Force | Out-Null
$backendPath = Join-Path $projectPath 'backend'
$originalOrigin = $env:APP_ORIGIN
$originalProxy = $env:MI_BACKEND_URL
$env:APP_ORIGIN = "http://localhost:$WebPort"
$env:MI_BACKEND_URL = "http://127.0.0.1:$ApiPort"
$apiProcess = $null

try {
  Push-Location $backendPath
  try {
    & $pythonBinary -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
  } finally {
    Pop-Location
  }

  $apiProcess = Start-Process -FilePath $pythonBinary -WorkingDirectory $backendPath -WindowStyle Hidden `
    -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', $ApiPort, '--no-access-log') `
    -PassThru -RedirectStandardOutput (Join-Path $logsPath 'dev-api.out.log') `
    -RedirectStandardError (Join-Path $logsPath 'dev-api.err.log')

  $ready = $false
  for ($attempt = 0; $attempt -lt 25; $attempt++) {
    if ($apiProcess.HasExited) { break }
    try {
      $health = Invoke-RestMethod "$env:MI_BACKEND_URL/api/v1/health" -TimeoutSec 1
      if ($health.data.status -eq 'ok') { $ready = $true; break }
    } catch {
      Start-Sleep -Milliseconds 350
    }
  }
  if (-not $ready) { throw 'API did not start. See .runtime/dev-api.err.log.' }

  Push-Location $frontendPath
  try {
    npm.cmd run dev -- --port $WebPort --strictPort
    if ($LASTEXITCODE -ne 0) { throw 'Vite did not start.' }
  } finally {
    Pop-Location
  }
} finally {
  if ($apiProcess -and -not $apiProcess.HasExited) { Stop-Process -Id $apiProcess.Id }
  $env:APP_ORIGIN = $originalOrigin
  $env:MI_BACKEND_URL = $originalProxy
}
