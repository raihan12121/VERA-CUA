$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$hcuRoot = Join-Path $projectRoot "tools\vendor\Hybrid-Computer-Use"
$outputRoot = Join-Path $projectRoot "artifacts\hcu"
$binary = Join-Path $outputRoot "computer-use"
if (-not (Test-Path $binary)) {
    throw "Build HCU first with scripts\build-hcu.ps1"
}

$sourceMount = "${hcuRoot}:/repo:ro"
$binaryMount = "${outputRoot}:/hcu:ro"
& docker run --rm --volume $sourceMount --volume $binaryMount `
    python:3.12-slim timeout 25s python3 /repo/scripts/smoke-mcp.py /hcu/computer-use
if ($LASTEXITCODE -ne 0) {
    throw "HCU MCP smoke check failed with exit code $LASTEXITCODE"
}
