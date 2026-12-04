$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Create the project environment first: py -3.14 -m venv .venv"
}

& $python -m pip install --upgrade "pywinauto==0.6.9" "Pillow>=11.3"
if ($LASTEXITCODE -ne 0) { throw "Windows CUA dependency installation failed." }
& $python -c "from pywinauto import Desktop; from PIL import Image; print('Windows UI Automation and screenshot dependencies are ready.')"
if ($LASTEXITCODE -ne 0) { throw "Windows CUA dependency verification failed." }
