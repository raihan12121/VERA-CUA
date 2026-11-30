param(
    [ValidateSet("A", "B", "C", "D")]
    [string]$Arm = "D",
    [string]$Model = "system.ai.gemma-3-12b"
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($env:DATABRICKS_TOKEN)) {
    throw "Set DATABRICKS_TOKEN in this PowerShell process before running this script."
}
if ([string]::IsNullOrWhiteSpace($env:DATABRICKS_HOST)) {
    throw "Set DATABRICKS_HOST to the HTTPS Databricks workspace origin."
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$environmentRoot = Join-Path $projectRoot "environment"
$outputRoot = Join-Path $projectRoot "outputs\databricks-synthetic"
$osworldSitePackages = Join-Path $projectRoot "tools\vendor\OSWorld-V2\.venv\lib\python3.12\site-packages"
$image = "vera-cua-hcu-synthetic:local"
$binary = Join-Path $projectRoot "artifacts\hcu\computer-use"
if (-not (Test-Path $binary)) { throw "Build HCU first with scripts\build-hcu.ps1" }
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null

& docker build --file (Join-Path $environmentRoot "Dockerfile.hcu-synthetic") --tag $image $environmentRoot
if ($LASTEXITCODE -ne 0) { throw "Synthetic desktop image build failed with exit code $LASTEXITCODE" }

$mounts = @(
    "type=bind,source=$(Join-Path $projectRoot 'src'),target=/workspace/src,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'scripts\run_databricks_synthetic.py'),target=/workspace/scripts/run_databricks_synthetic.py,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'examples\synthetic_gtk_target.py'),target=/workspace/examples/synthetic_gtk_target.py,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'artifacts\hcu'),target=/workspace/artifacts/hcu,readonly",
    "type=bind,source=$outputRoot,target=/workspace/outputs/databricks-synthetic",
    "type=bind,source=$osworldSitePackages,target=/osworld-site,readonly"
)
$arguments = @(
    "run", "--rm", "--network", "bridge", "--read-only", "--pids-limit", "128",
    "--memory", "1g", "--cpus", "2", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
    "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m,mode=1777", "--env", "VERA_EXPERIMENT_ARM=$Arm",
    "--env", "VERA_MODEL_MODE=1", "--env", "DATABRICKS_HOST", "--env", "DATABRICKS_TOKEN",
    "--env", "DATABRICKS_MODEL=$Model"
)
foreach ($mount in $mounts) { $arguments += @("--mount", $mount) }
$arguments += $image
& docker @arguments
if ($LASTEXITCODE -ne 0) { throw "Databricks synthetic run failed with exit code $LASTEXITCODE" }
