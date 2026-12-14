param([switch]$Backend)

$projectRoot = $PSScriptRoot
$frontend = Join-Path $projectRoot 'frontend'

$pythonCandidates = @()
if (-not [string]::IsNullOrWhiteSpace($env:PYTHON_EXE)) { $pythonCandidates += $env:PYTHON_EXE }
if (-not [string]::IsNullOrWhiteSpace($env:CONDA_PREFIX)) { $pythonCandidates += (Join-Path $env:CONDA_PREFIX 'python.exe') }
$pythonCandidates += @(
    'C:\Users\Admin\anaconda3\envs\pytorch-learn\python.exe',
    (Join-Path $projectRoot '.venv\Scripts\python.exe')
)
$python = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1

if (-not $python) {
    Write-Error 'Python environment not found. Activate your Anaconda environment (e.g. pytorch-learn) or set $env:PYTHON_EXE.'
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
    if ([string]::IsNullOrWhiteSpace($env:PIPELINE_MODE)) {
        $env:PIPELINE_MODE = 'yolo'
    }
    if ($env:PIPELINE_MODE -eq 'yolo' -and [string]::IsNullOrWhiteSpace($env:YOLO_WEIGHTS)) {
        foreach ($candidate in @('models\yolov8n.pt', 'yolov8n.pt', 'weights\yolov8n.pt')) {
            $full = Join-Path $projectRoot $candidate
            if (Test-Path -LiteralPath $full -PathType Leaf) {
                $env:YOLO_WEIGHTS = $full
                break
            }
        }
    }
    if ($env:PIPELINE_MODE -eq 'yolo' -and [string]::IsNullOrWhiteSpace($env:YOLO_WEIGHTS)) {
        Write-Error 'YOLOv8 weights not found. Place yolov8n.pt under models\ or set $env:YOLO_WEIGHTS (or set $env:PIPELINE_MODE="mock" explicitly).'
        exit 1
    }
    Write-Host "Using Python: $python"
    Write-Host 'Starting backend at http://127.0.0.1:8000'
    if ($env:PIPELINE_MODE -eq 'yolo') {
        Write-Host ('Pipeline mode: yolo (weights: ' + $env:YOLO_WEIGHTS + ')')
    } else {
        Write-Host 'Pipeline mode: mock (explicitly requested)'
    }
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
