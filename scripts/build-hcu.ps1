$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$hcuRoot = Join-Path $projectRoot "tools\vendor\Hybrid-Computer-Use"
$version = (Get-Content (Join-Path $hcuRoot "VERSION") -Raw).Trim()
if ($version -notmatch '^[0-9A-Za-z.+-]+$') {
    throw "Unexpected HCU version string: $version"
}

$outputRoot = Join-Path $projectRoot "artifacts\hcu"
New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null
$sourceMount = "${hcuRoot}:/src"
$outputMount = "${outputRoot}:/out"
$buildCommand = 'cd computer-use && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags "-s -w -X main.version=' + $version + '" -o /out/computer-use ./cmd/computer-use'

& docker run --rm --volume $sourceMount --volume $outputMount --workdir /src `
    golang@sha256:8bee1901f1e530bfb4a7850aa7a479d17ae3a18beb6e09064ed54cfd245b7191 `
    sh -c $buildCommand
if ($LASTEXITCODE -ne 0) {
    throw "HCU build failed with exit code $LASTEXITCODE"
}

$binary = Join-Path $outputRoot "computer-use"
if (-not (Test-Path $binary)) {
    throw "Build reported success but the HCU binary is missing: $binary"
}
Get-Item $binary | Select-Object FullName, Length
