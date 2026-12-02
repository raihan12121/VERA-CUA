param(
    [ValidateSet("databricks", "groq")]
    [string]$Provider = "databricks",
    [ValidateSet("A", "B", "C", "D")]
    [string]$Arm = "D",
    [string]$Model = ""
)

$ErrorActionPreference = "Stop"
if ($Provider -eq "groq") {
    if ([string]::IsNullOrWhiteSpace($env:GROQ_API_KEY)) { throw "Set GROQ_API_KEY in this PowerShell process." }
    if ([string]::IsNullOrWhiteSpace($Model)) { $Model = "qwen/qwen3.8-27b" }
    $modelEnvironment = "GROQ_MODEL=$Model"
} else {
    if ([string]::IsNullOrWhiteSpace($env:DATABRICKS_TOKEN)) { throw "Set DATABRICKS_TOKEN in this PowerShell process." }
    if ([string]::IsNullOrWhiteSpace($env:DATABRICKS_HOST)) { throw "Set DATABRICKS_HOST to the HTTPS workspace origin." }
    if ([string]::IsNullOrWhiteSpace($Model)) { $Model = "system.ai.gemma-3-12b" }
    $modelEnvironment = "DATABRICKS_MODEL=$Model"
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$environmentRoot = Join-Path $projectRoot "environment"
$outputRoot = Join-Path $projectRoot "outputs\$Provider-synthetic"
$osworldSitePackages = Join-Path $projectRoot "tools\vendor\OSWorld-V2\.venv\lib\python3.12\site-packages"
$image = "vera-cua-hcu-synthetic:local"
$binary = Join-Path $projectRoot "artifacts\hcu\computer-use"
if (-not (Test-Path $binary)) { throw "Build HCU first with scripts\build-hcu.ps1" }
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null

& docker build --file (Join-Path $environmentRoot "Dockerfile.hcu-synthetic") --tag $image $environmentRoot
if ($LASTEXITCODE -ne 0) { throw "Synthetic desktop image build failed with exit code $LASTEXITCODE" }

$mounts = @(
    "type=bind,source=$(Join-Path $projectRoot 'src'),target=/workspace/src,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'scripts\run_model_synthetic.py'),target=/workspace/scripts/run_model_synthetic.py,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'examples\synthetic_gtk_target.py'),target=/workspace/examples/synthetic_gtk_target.py,readonly",
    "type=bind,source=$(Join-Path $projectRoot 'artifacts\hcu'),target=/workspace/artifacts/hcu,readonly",
    "type=bind,source=$outputRoot,target=/workspace/outputs/$Provider-synthetic",
    "type=bind,source=$osworldSitePackages,target=/osworld-site,readonly"
)
$arguments = @(
    "run", "--rm", "--network", "bridge", "--read-only", "--pids-limit", "128",
    "--memory", "1g", "--cpus", "2", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
    "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m,mode=1777", "--env", "VERA_EXPERIMENT_ARM=$Arm",
    "--env", "VERA_MODEL_MODE=1", "--env", "VERA_MODEL_PROVIDER=$Provider", "--env", $modelEnvironment
)
if ($Provider -eq "groq") {
    $arguments += @("--env", "GROQ_API_KEY")
} else {
    $arguments += @("--env", "DATABRICKS_HOST", "--env", "DATABRICKS_TOKEN")
}
foreach ($mount in $mounts) { $arguments += @("--mount", $mount) }
$arguments += $image
& docker @arguments
if ($LASTEXITCODE -ne 0) { throw "$Provider synthetic run failed with exit code $LASTEXITCODE" }
