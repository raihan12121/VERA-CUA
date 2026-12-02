param(
    [string]$WindowTitle,
    [string]$Task,
    [string]$ExpectedText,
    [string]$Model = "qwen/qwen3.8-27b"
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Create .venv and run scripts\setup-windows-cua.ps1 first." }
if ([string]::IsNullOrWhiteSpace($env:GROQ_API_KEY)) { throw "GROQ_API_KEY is required in this process." }
if ([string]::IsNullOrWhiteSpace($WindowTitle)) { $WindowTitle = Read-Host "Exact title of the one visible window to control" }
if ([string]::IsNullOrWhiteSpace($Task)) { $Task = Read-Host "Task for the selected window" }
if ([string]::IsNullOrWhiteSpace($ExpectedText)) { $ExpectedText = Read-Host "Text to verify independently in the selected window" }

$env:PYTHONPATH = Join-Path $projectRoot "src"
$env:VERA_WINDOW_TITLE = $WindowTitle
$env:VERA_TASK = $Task
$env:VERA_EXPECTED_TEXT = $ExpectedText
$env:GROQ_MODEL = $Model
try {
    & $python (Join-Path $PSScriptRoot "run_windows_cua.py")
    if ($LASTEXITCODE -ne 0) { throw "Windows CUA run failed with exit code $LASTEXITCODE." }
} finally {
    Remove-Item Env:VERA_WINDOW_TITLE, Env:VERA_TASK, Env:VERA_EXPECTED_TEXT -ErrorAction SilentlyContinue
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    Remove-Item Env:GROQ_MODEL -ErrorAction SilentlyContinue
}
