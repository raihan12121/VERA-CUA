param(
    [ValidateSet("A", "B", "C", "D")]
    [string]$Arm = "D"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$environmentRoot = Join-Path $projectRoot "environment"
$outputRoot = Join-Path $projectRoot "outputs\synthetic-smoke"
$osworldSitePackages = Join-Path $projectRoot "tools\vendor\OSWorld-V2\.venv\lib\python3.12\site-packages"
$image = "vera-cua-hcu-synthetic:local"
$binary = Join-Path $projectRoot "artifacts\hcu\computer-use"
if (-not (Test-Path $binary)) {
    throw "Build HCU first with scripts\build-hcu.ps1"
}
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null

& docker build --file (Join-Path $environmentRoot "Dockerfile.hcu-synthetic") `
    --tag $image $environmentRoot
if ($LASTEXITCODE -ne 0) {
    throw "Synthetic desktop image build failed with exit code $LASTEXITCODE"
}

$mounts = @(
    "type=bind,source=$(Join-Path $projectRoot 'src'),target=/workspace/src,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'scripts\check_hcu_capture.py'),target=/workspace/scripts/check_hcu_capture.py,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'examples\synthetic_gtk_target.py'),target=/workspace/examples/synthetic_gtk_target.py,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'artifacts\hcu'),target=/workspace/artifacts/hcu,readonly",
    "type=bind,source=$outputRoot,target=/workspace/outputs/synthetic-smoke",
    "type=bind,source=$osworldSitePackages,target=/osworld-site,readonly"
)
$arguments = @("run", "--rm", "--network", "none", "--read-only", "--pids-limit", "128", "--memory", "1g", "--cpus", "2", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m,mode=1777", "--env", "VERA_EXPERIMENT_ARM=$Arm")
foreach ($mount in $mounts) {
    $arguments += @("--mount", $mount)
}
$arguments += $image
& docker @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Synthetic HCU desktop check failed with exit code $LASTEXITCODE"
}
