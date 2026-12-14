param([switch]$Backend)

$projectRoot = $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$frontend = Join-Path $projectRoot 'frontend'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Error "Python environment not found: $python"
    exit 1
}

if ([string]::IsNullOrWhiteSpace($env:API_TOKEN)) {
    $tokenBytes = New-Object byte[] 32
    $tokenGenerator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $tokenGenerator.GetBytes($tokenBytes)
        $env:API_TOKEN = [Convert]::ToBase64String($tokenBytes)
    } finally {
        $tokenGenerator.Dispose()
    }
}

if ($Backend) {
    Set-Location -LiteralPath $projectRoot
    $env:API_USER = 'developer'
    $env:API_ROLE = 'admin'
    $env:GRAPH_REPOSITORY = 'memory'
    Write-Host 'Starting backend at http://127.0.0.1:8000'
    Write-Host ('Local session token (keep private): ' + $env:API_TOKEN)
    & $python -m uvicorn backend.app.config:create_from_environment --factory
    exit $LASTEXITCODE
}

if (-not (Test-Path -LiteralPath (Join-Path $frontend 'node_modules') -PathType Container)) {
    Write-Error 'Frontend dependencies not found. Run npm ci in the frontend directory first.'
    exit 1
}
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    Write-Error 'npm was not found. Install Node.js and ensure npm is on PATH.'
    exit 1
}

$hostExe = (Get-Process -Id $PID).Path
$scriptPath = Join-Path $projectRoot 'start-dev.ps1'
Start-Process -FilePath $hostExe -WorkingDirectory $projectRoot -WindowStyle Normal -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $scriptPath + '"'), '-Backend')
Write-Host 'Backend started in a new PowerShell window.'
Write-Host 'Starting frontend. Open http://127.0.0.1:5173/'
Write-Host ('Local session token (keep private): ' + $env:API_TOKEN)
Write-Host 'Stop the frontend with Ctrl+C, then close the backend window to stop the backend.'
Push-Location -LiteralPath $frontend
try {
    & npm.cmd run dev
    $frontendExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $frontendExitCode
