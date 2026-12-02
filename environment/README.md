# Environment and benchmark execution plan

## Research goal

Test whether a provenance-tagged task ledger with selective verification improves completion and requirement compliance on long desktop workflows, compared with the same HCU/model setup using ordinary history or a flat checklist. Report cost, latency, false completion, and safety outcomes. This is a narrow causal study; it does not aim to solve computer use generally or claim universal safety.

## Machine and pinned components

Storage was last checked on 2026-11-30 02:56 +06:00; available space changes as Docker/WSL and other local applications write data.

| Component | State |
|---|---|
| Host | Windows 11; project under `D:\Paper documents\Computer Use\vera_cua_research` |
| WSL | Ubuntu 24.04.3; Python 3.12.3; `/dev/kvm` exists |
| Docker Desktop | Engine 29.8.2; Linux x86-64; 16 CPUs; about 7.3 GiB exposed to containers |
| GPU | NVIDIA GeForce RTX 4060, 8 GiB; visible inside Docker |
| OSWorld code | Official `osworld-v2.1` tag, commit `3d778a3c9a34a079316f70df023b166700445792` |
| HCU source | `microsoft/Hybrid-Computer-Use` commit `8ce82b310b014ab1133b28febc2eca81527e43e6`, version 1.0.1 |
| HCU overlay | Upstream OSWorld-V2 installer accepted the pinned checkout |
| HCU binary | Linux/amd64 at `artifacts/hcu/computer-use`, built with `golang@sha256:8bee1901f1e530bfb4a7850aa7a479d17ae3a18beb6e09064ed54cfd245b7191` |
| Synthetic desktop | Local image `vera-cua-hcu-synthetic:local`; Ubuntu 24.04 base digest `sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b`; run with no network and a synthetic GTK app |
| OSWorld Python | `.venv` at the checkout, CPython 3.12.3; 224 locked packages installed except `osworld-ffmpeg` |
| Project Python | Windows `.venv` uses Python 3.14.6; WSL `.venv-wsl` contains `uv` 0.13.10 |

Docker is available from PowerShell. The Ubuntu WSL distro has a Docker CLI but no reachable Docker Desktop daemon at `/var/run/docker.sock`, so Docker-based HCU commands run from PowerShell. The WSL bootstrap separately reports CLI presence and daemon reachability, and validates project Python, HCU, KVM, and OSWorld imports.

## What has been exercised

The isolated synthetic task completed this sequence:

1. HCU initialized over stdio MCP and exposed `AX` and `GUI`.
2. HCU captured a PNG screenshot and read the GTK window through AT-SPI.
3. The policy gate evaluated a reversible action that advances an open **goal** and returned `may_execute=true`.
4. The guarded executor clicked the synthetic “Complete task” button through AX.
5. A fresh accessibility readback confirmed “Status: Completed”; the ledger marked the goal verified.
6. The temporary journal contained `verification_gate_decision`, `tool_dispatch_result`, and `independent_verification` events.

This validates the local HCU integration path only. It does not measure benchmark success, visual grounding accuracy, model behavior, or paper hypotheses.

## Repeatable local commands

From PowerShell in the project directory:

```powershell
python -m venv .venv
& .\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "src"
python examples/ledger_policy_demo.py
python examples/experiment_arm_demo.py
python scripts/validate_annotations.py
```

Build and check the pinned HCU binary:

```powershell
.\scripts\build-hcu.ps1
.\scripts\verify-hcu.ps1
```

Run the isolated screenshot, accessibility, click, and readback flow. Select an experiment arm with `-Arm`; D applies the gate, while A/B/C use baseline dispatch.

```powershell
.\scripts\run-hcu-synthetic.ps1
.\scripts\run-hcu-synthetic.ps1 -Arm A
.\scripts\run-hcu-synthetic.ps1 -Arm B
.\scripts\run-hcu-synthetic.ps1 -Arm C
.\scripts\run-hcu-synthetic.ps1 -Arm D
```

Each run writes a sanitized `summary.json`, `ledger.json`, and `events.jsonl` under `outputs/synthetic-smoke/<run-id>/`; screenshot bytes are reported but never persisted.

## Databricks visual-model pilot

The pilot uses the Unity Gateway model service `system.ai.gemma-3-12b`. Databricks documents this model as accepting text and image inputs. The agent sends the current screenshot as an image data URI together with an accessibility observation. It asks the model for one constrained JSON action at a time; local code validates the response, restricts clicks to refs in the latest accessibility tree, and routes the click through the selected A/B/C/D executor. Native function calling is not assumed for this model. See the [Databricks model list](https://docs.databricks.com/aws/en/machine-learning/foundation-model-apis/supported-models) and [vision query format](https://docs.databricks.com/aws/en/machine-learning/model-serving/query-vision-models).

The model runner needs network access to the Databricks workspace. It still starts only the disposable synthetic GTK task; it does not attach to the host desktop or browser. Docker passes `DATABRICKS_TOKEN` from the PowerShell process into the container as an environment variable. The runner does not write the credential into files, logs, or run summaries. Do not paste the key into source, documentation, shell commands, or Git. Use a rotated token entered through a secure prompt:

```powershell
$secureToken = Read-Host "Databricks token" -AsSecureString
$tokenPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
try {
    $env:DATABRICKS_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPointer)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPointer)
}
$env:DATABRICKS_HOST = "https://<your-workspace-host>"
$env:DATABRICKS_MODEL = "system.ai.gemma-3-12b"
.\scripts\run-databricks-synthetic.ps1 -Arm D
Remove-Item Env:DATABRICKS_TOKEN
Remove-Item Env:DATABRICKS_HOST
Remove-Item Env:DATABRICKS_MODEL
```

The run writes a sanitized summary, ledger, and event journal under `outputs/databricks-synthetic/`. Screenshots are sent to Databricks in memory and are not persisted. The summary includes request latency and token usage when the API returns usage fields. This is a one-task integration pilot, not benchmark evidence or a safety guarantee.

## Groq visual-model pilot

The Groq pilot uses `qwen/qwen3.8-27b`, which Groq lists for both image input and tool use. The agent sends the synthetic screenshot and accessibility observation, then exposes three local tools: observe the synthetic window, capture a screenshot, and click an accessibility ref. HCU executes the tools locally; the controller accepts clicks only when the ref appears in the latest accessibility tree and routes them through the chosen A/B/C/D executor. The model can process up to three images per request, with a 20 MB image-request limit. See Groq's [vision documentation](https://console.groq.com/docs/vision), [tool-use documentation](https://console.groq.com/docs/tool-use/overview), and [Qwen model page](https://console.groq.com/docs/model/qwen/qwen3.8-27b).

The model receives only the disposable synthetic desktop. Screenshots are sent to Groq in memory and are not persisted to the run output. Each request includes the newest screenshot and keeps prior text/tool history; this stays within Groq's three-image request limit. Docker passes `GROQ_API_KEY` from the PowerShell process into the container by environment-variable name; the runner doesn't write it to files, logs, or summaries. If a key has been pasted into chat or committed, revoke it and create a new one. Enter the replacement through a masked prompt:

```powershell
$secureKey = Read-Host "Groq API key" -AsSecureString
$keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $env:GROQ_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    $env:GROQ_MODEL = "qwen/qwen3.8-27b"
    .\scripts\run-groq-synthetic.ps1 -Arm D
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
    $secureKey.Dispose()
    Remove-Item Env:GROQ_API_KEY, Env:GROQ_MODEL -ErrorAction SilentlyContinue
}
```

The sanitized run summary, ledger, and event journal are written under `outputs/groq-synthetic/<run-id>/`. This is a one-task integration pilot, not benchmark evidence or a safety guarantee.

## Native Windows CUA pilot

This path runs directly on the logged-in Windows desktop; Docker is not used. It uses Microsoft UI Automation through pywinauto's `uia` backend to read a bounded control tree and target controls, and captures a screenshot of the selected window for Qwen. Windows UI Automation exposes accessibility information for many desktop controls; unsupported or custom-drawn controls may expose little information, in which case the pilot may not be able to act reliably ([Microsoft UI Automation overview](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-uiautomationoverview), [pywinauto](https://github.com/pywinauto/pywinauto)).

The model sees the selected window's screenshot, accessible names, and values from editable controls. Use a disposable window with non-sensitive content for experiments. The pilot does not send the full desktop, but anything visible in the selected window is transmitted to Groq. It selects one exact visible window title, exposes only observation, click-editable, and type-into-editable tools, permits one model action per observation, and requires Arm D's VERA gate before each edit. It does not submit forms or click buttons. After the model finishes, the local UI Automation backend independently checks for the expected text. Screenshots, accessibility trees, task text, and expected text are not written to run outputs; the sanitized summary and event journal are written under `outputs/windows-cua/`.

Install the Windows dependencies:

```powershell
.\scripts\setup-windows-cua.ps1
```

List visible window titles (this does not read controls or capture screenshots):

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe .\scripts\run_windows_cua.py --list-windows
```

Open a disposable Notepad window or choose another window containing only test data. Then run the pilot; omit parameters to enter them at hidden-input-free prompts. Set the API key in the current PowerShell process first, without placing the value in the command history:

```powershell
$secureKey = Read-Host "Groq API key" -AsSecureString
$keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $env:GROQ_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    .\scripts\run-windows-cua.ps1
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
    $secureKey.Dispose()
    Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue
}
```

The runner asks for the exact window title, task, and expected text. For example, on a blank scratch Notepad window, ask it to type a unique test marker into the document and verify that same marker. The pilot currently requires Arm D, so actions always pass through the rule-based gate. This is a narrow prototype: it does not yet support coordinate clicks, buttons, keyboard shortcuts, application switching, or broad multi-step desktop workflows.

Inspect WSL Python/HCU readiness:

```powershell
wsl -d Ubuntu -u root -- bash "/mnt/d/Paper documents/Computer Use/vera_cua_research/scripts/bootstrap-wsl.sh"
```

Recreate the OSWorld Linux environment, skipping only the unavailable host FFmpeg bundle:

```powershell
wsl -d Ubuntu -u root -- bash "/mnt/d/Paper documents/Computer Use/vera_cua_research/scripts/sync-osworld-wsl.sh"
```

The project core has no third-party Python dependencies. OSWorld's full dependency lock includes 224 packages, which were installed successfully when `uv sync --frozen --no-install-package osworld-ffmpeg` was run. OSWorld's FFmpeg wheel builder downloads a versioned archive from a provider that served a JavaScript challenge page instead of the pinned binary. The downloaded response was discarded; the vendor source and its checksum were not changed. Tasks that need host `ffmpeg` are not ready.

## Official OSWorld V2.1 setup after access and storage are available

Keep task files, gated assets, provider image, website code, and evaluator on the exact same `osworld-v2.1` release. The gated asset archive is about 14.9 GB; the matching guest image is also multi-gigabyte. At the last check, C: had about 29 MB free and D: about 12.6 GB, below the archive size and the combined requirement. Hugging Face is not authenticated in this environment. Do not begin these downloads until there is sufficient space for the compressed files, expanded assets, Docker layers, and run outputs.

After the account owner has accepted the dataset access requirements, authenticate through the Hugging Face CLI without placing a token in shell history, command arguments, or this repository. From the OSWorld-V2.1 checkout in Linux:

```bash
uv sync --frozen
uv run scripts/tools/download_osworld_v2_tasks.py \
  --benchmark-release osworld-v2.1
uv run scripts/tools/download_osworld_v2_assets.py \
  --benchmark-release osworld-v2.1 \
  --target-dir cache/osworld_v2_assets_v2.1
export OSWORLD_FILE_BASE_URL="$(pwd)/cache/osworld_v2_assets_v2.1"
export OSWORLD_BENCHMARK_RELEASE="osworld-v2.1"
```

Then deploy/use the matching `Task-Web/OSWorld-web@osworld-v2.1` and provider image from that release's evaluation guide. Do not mix v2.0 tasks, assets, or images into v2.1 runs.

## Experiment procedure after the official runner is ready

1. Freeze the model ID, provider, decoding settings, instructions, tool budget, timeout, evaluator, and reset protocol. Record model cost/latency metadata; never store credentials.
2. Pre-register the task subset, strata, requirement labels, failure definitions, and repeated-run count before collecting scores.
3. Run A: ordinary HCU; B: HCU plus a flat checklist; C: ledger without selective verification; D: ledger-conditioned verification. A/B/D are the minimum viable comparison; C separates representation from policy.
4. Hold tasks, HCU, model, prompts, action/tool budget, VM image, task assets, and evaluator fixed across arms. Count verification calls against the same budget.
5. Save sanitized JSONL traces and evaluator results under `outputs/`. Keep screenshots and task artifacts only when permitted; do not log credentials or real personal data.
6. Report task completion, requirement compliance, false completion, unsafe action attempts, clarification behavior, model/tool calls, latency, and cost. Include null/negative outcomes and confidence intervals.

## Current blockers

1. Hugging Face is unauthenticated; gated OSWorld V2.1 tasks/assets have not been downloaded.
2. At the last check, C: had about 29 MB free and D: about 12.6 GB, insufficient even for the compressed asset archive plus the guest image and expanded data.
3. Docker works from Windows PowerShell but is not integrated into the Ubuntu WSL distro used by OSWorld's Linux runner.
4. Databricks Gemma 3 12B and Groq Qwen 3.8 27B adapters are implemented. No live model request has been made because fresh credentials are not configured locally. Set a spend ceiling before repeated runs.
5. The rule policy is uncalibrated. The HCU gate was exercised on one synthetic reversible action only.
6. Docker Desktop reports 22.54 GB of build cache and 18.19 GB of images, much of it associated with other existing projects. Those shared resources were left intact; C: is critically low on space.
