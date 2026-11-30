#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OSWORLD_ROOT="$PROJECT_ROOT/tools/vendor/OSWorld-V2"
UV="$PROJECT_ROOT/.venv-wsl/bin/uv"

if [[ ! -x "$UV" ]]; then
  echo "uv is missing from .venv-wsl; install it with:"
  printf '  "%s/bin/python" -m pip install uv\n' "$PROJECT_ROOT/.venv-wsl"
  exit 2
fi

expected="3d778a3c9a34a079316f70df023b166700445792"
actual="$(git -C "$OSWORLD_ROOT" rev-parse HEAD)"
if [[ "$actual" != "$expected" ]]; then
  echo "OSWorld checkout is not the recorded V2.1 revision: $actual" >&2
  exit 3
fi

export UV_CACHE_DIR="$PROJECT_ROOT/.cache/uv"
echo "Syncing the frozen OSWorld lock while skipping only its blocked host FFmpeg bundle."
exec "$UV" sync --frozen --no-install-package osworld-ffmpeg \
  --project "$OSWORLD_ROOT" --python /usr/bin/python3
