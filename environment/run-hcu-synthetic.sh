#!/usr/bin/env bash
set -euo pipefail

export DISPLAY=:99
export GTK_A11Y=always
export GTK_MODULES=gail:atk-bridge
export HOME=/tmp/home
export XDG_CACHE_HOME=/tmp/cache
export XDG_RUNTIME_DIR=/tmp/runtime
export PYTHONPATH="/workspace/src:/osworld-site:/usr/lib/python3/dist-packages"

mkdir -p "$HOME" "$XDG_CACHE_HOME" "$XDG_RUNTIME_DIR"
chmod 0700 "$XDG_RUNTIME_DIR"

if [[ "${VERA_DBUS_SESSION:-0}" != "1" ]]; then
  exec dbus-run-session -- env VERA_DBUS_SESSION=1 /usr/local/bin/run-hcu-synthetic
fi

Xvfb :99 -screen 0 1280x800x24 -nolisten tcp -noreset &
xvfb_pid=$!
openbox_pid=""
app_pid=""
cleanup() {
  if [[ -n "$app_pid" ]]; then kill "$app_pid" 2>/dev/null || true; fi
  if [[ -n "$openbox_pid" ]]; then kill "$openbox_pid" 2>/dev/null || true; fi
  kill "$xvfb_pid" 2>/dev/null || true
  wait "$app_pid" 2>/dev/null || true
  wait "$openbox_pid" 2>/dev/null || true
  wait "$xvfb_pid" 2>/dev/null || true
}
trap cleanup EXIT

for _ in $(seq 1 50); do
  if xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then break; fi
  sleep 0.1
done
xdpyinfo -display "$DISPLAY" >/dev/null
openbox --sm-disable >/dev/null 2>&1 &
openbox_pid=$!
for _ in $(seq 1 50); do
  if wmctrl -m >/dev/null 2>&1; then break; fi
  sleep 0.1
done
wmctrl -m >/dev/null

if [[ "${VERA_MODEL_MODE:-0}" == "1" ]]; then
  python3 /workspace/scripts/run_model_synthetic.py \
    --provider "${VERA_MODEL_PROVIDER:-databricks}" \
    --binary /workspace/artifacts/hcu/computer-use \
    --arm "${VERA_EXPERIMENT_ARM:-D}"
else
  python3 /workspace/scripts/check_hcu_capture.py \
    --binary /workspace/artifacts/hcu/computer-use \
    --arm "${VERA_EXPERIMENT_ARM:-D}"
fi
