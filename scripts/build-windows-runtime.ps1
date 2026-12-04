$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    throw "The VERA desktop runtime must be bundled on Windows."
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$resourceDir = Join-Path $projectRoot "apps\desktop\src-tauri\resources"
$buildDir = Join-Path $projectRoot ".cache\pyinstaller"
New-Item -ItemType Directory -Force -Path $resourceDir, $buildDir | Out-Null

$arguments = @(
    "run", "--project", $projectRoot, "--locked",
    "--extra", "windows",
    "--extra", "runtime-build",
    "--",
    "python", "-m", "PyInstaller",
    "--clean", "--noconfirm", "--onefile", "--console",
    "--name", "vera-runtime",
    "--paths", (Join-Path $projectRoot "src"),
    "--distpath", $resourceDir,
    "--workpath", (Join-Path $buildDir "work"),
    "--specpath", $buildDir,
    "--hidden-import", "vera_cua.windows_uia",
    "--hidden-import", "win32timezone",
    "--hidden-import", "comtypes.client",
    "--collect-all", "pywinauto",
    "--collect-all", "comtypes",
    "--collect-all", "PIL",
    (Join-Path $PSScriptRoot "vera_runtime_entry.py")
)

& uv @arguments
if ($LASTEXITCODE -ne 0) {
    throw "The bundled Windows runtime build failed."
}

$runtimeExecutable = Join-Path $resourceDir "vera-runtime.exe"
if (-not (Test-Path $runtimeExecutable)) {
    throw "PyInstaller completed without producing the expected runtime executable."
}
Write-Host "Bundled Windows runtime: $runtimeExecutable"
