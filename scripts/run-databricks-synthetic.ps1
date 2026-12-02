param(
    [ValidateSet("A", "B", "C", "D")]
    [string]$Arm = "D",
    [string]$Model = "system.ai.gemma-3-12b"
)

$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "run-model-synthetic.ps1") -Provider databricks -Arm $Arm -Model $Model
