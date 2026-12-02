param(
    [ValidateSet("A", "B", "C", "D")]
    [string]$Arm = "D",
    [string]$Model = "qwen/qwen3.8-27b"
)

$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "run-model-synthetic.ps1") -Provider groq -Arm $Arm -Model $Model
