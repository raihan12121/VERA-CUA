#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_ENV="$PROJECT_ROOT/.venv-wsl"
HCU_BINARY="$PROJECT_ROOT/artifacts/hcu/computer-use"

python3 -m venv "$PYTHON_ENV"
PYTHONPATH="$PROJECT_ROOT/src" "$PYTHON_ENV/bin/python" -c \
  'import vera_cua; print("VERA-CUA source import: ready")'

if [[ -x "$HCU_BINARY" ]]; then
  "$HCU_BINARY" --version
  PYTHONPATH="$PROJECT_ROOT/src" "$PYTHON_ENV/bin/python" \
    "$PROJECT_ROOT/scripts/list_hcu_tools.py"
else
  echo "HCU binary not built yet; run scripts/build-hcu.ps1 from PowerShell."
fi

if [[ -c /dev/kvm ]]; then
  echo "KVM device: available"
else
  echo "KVM device: unavailable"
fi

if command -v docker >/dev/null 2>&1; then
  if docker info --format '{{.ServerVersion}} {{.OSType}}' >/dev/null 2>&1; then
    printf 'Docker daemon from WSL: %s\n' "$(docker info --format '{{.ServerVersion}} {{.OSType}}')"
  else
    echo "Docker CLI: present in WSL, but Docker Desktop daemon is not reachable; use PowerShell Docker scripts."
  fi
else
  echo "Docker CLI: not installed in this WSL distro; use the PowerShell Docker scripts."
fi

if [[ -x "$PROJECT_ROOT/tools/vendor/OSWorld-V2/.venv/bin/python" ]]; then
  "$PROJECT_ROOT/tools/vendor/OSWorld-V2/.venv/bin/python" -c \
    'import desktop_env; print("OSWorld desktop_env import: ready")'
  if ! "$PROJECT_ROOT/tools/vendor/OSWorld-V2/.venv/bin/python" -c \
    'import osworld_ffmpeg' >/dev/null 2>&1; then
    echo "OSWorld FFmpeg bundle: not installed; its upstream artifact endpoint returned an anti-bot page."
  fi
fi

echo "WSL project bootstrap complete. A full official task run still needs the gated assets, guest image, and model endpoint."
