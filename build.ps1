$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $project '.venv'

if (-not (Test-Path -LiteralPath $venv)) {
    python -m venv $venv
}

$python = Join-Path $venv 'Scripts\python.exe'
& $python -m pip install --upgrade pip
& $python -m pip install -r (Join-Path $project 'requirements.txt')
& $python (Join-Path $project 'generate_assets.py')
& $python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name CameraAutoBrightness `
    --icon (Join-Path $project 'assets\camera-auto-brightness.ico') `
    --collect-all screen_brightness_control `
    (Join-Path $project 'camera_auto_brightness.py')

Write-Host "Built: $project\dist\CameraAutoBrightness.exe"
