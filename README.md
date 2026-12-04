# VERA-CUA Research Prototype

> **Desktop product build:** A Windows desktop shell is being implemented under [`apps/desktop`](apps/desktop/README.md). The first milestone is a UI preview; it does not yet connect to a model or control desktop windows. See the [product spec](docs/product/PRODUCT_SPEC.md), [architecture](docs/architecture/ARCHITECTURE.md), and [implementation plan](docs/IMPLEMENTATION_PLAN.md).

This repository contains the first runnable implementation slice for the study:

> Does a provenance-tagged task ledger help a hybrid computer-use agent verify long workflows better than ordinary history or a flat checklist?

The project now includes a model-agnostic ledger, a pre-action gate, an append-only JSONL journal, an HCU MCP client, and a matched A/B/C/D harness seam. A disposable GTK task has completed one screenshot, AX observation, policy-gated click, and independent AX readback. This is an integration smoke run, not an OSWorld result. The official benchmark setup still needs gated task assets, the matching guest image, a usable Docker connection from its Linux runner, and a locally configured credential for the selected model provider.

## Current scope

- Structured user requirements and evidence with source provenance.
- Revision-scoped evidence: an explicit user revision invalidates the support and verification associated with the earlier wording.
- Explicit goal-versus-constraint typing: open goals may be advanced; unresolved constraints can pause an action that touches them.
- An auditable verification-selection policy conditioned on open ledger requirements and typed action consequences.
- JSONL trajectory event serialization.
- A pre-action gate that returns an explicit `may_execute` result and journals its decision against the ledger version.
- A/B/C/D task-memory projections; C and D receive identical ledger content, and only D enables the pre-action gate.
- Agent-facing ledger projection filters evaluator-only evidence and projects requirement status without hidden evaluator records.
- HCU stdio MCP client and guarded executor that records decisions and action outcomes.
- Databricks Unity Gateway and Groq Chat Completions clients that read credentials from process environment variables.
- Gemma 3 12B multimodal pilot with validated JSON actions, plus Groq Qwen 3.8 27B with native local function calls; both use screenshot/accessibility grounding and matched experiment-arm dispatch.
- HCU Linux MCP binary and OSWorld-V2.1-compatible HCU overlay.
- Native Windows UI Automation pilot: one exact visible window, bounded UIA tree and window screenshot, editable-control actions, and an independent readback through the same ledger gate.
- No trajectory-level risk budget, world-model simulation, real accounts, or autonomous external actions.

The policy is a prototype rule set, not a calibrated risk estimator and not a safety guarantee.

## Environment

Requirements: Python 3.11 or later. The core uses only the Python standard library.

On Windows PowerShell:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
```

If Python 3.14 is unavailable, use an installed Python 3.11+ version by changing `-3.14`.

Run the illustrative example with:

```powershell
$env:PYTHONPATH = "src"
python examples/ledger_policy_demo.py
```

## Package layout

- `src/vera_cua/models.py`: ledger and action datatypes.
- `src/vera_cua/ledger.py`: trusted requirement and evidence operations.
- `src/vera_cua/policy.py`: deterministic verification-selection baseline.
- `src/vera_cua/hcu_mcp.py`: Linux stdio MCP client, D-only policy gate, and common A/B/C/D action dispatcher.
- `src/vera_cua/databricks.py`: dependency-free Databricks Unity Gateway Chat Completions adapter.
- `src/vera_cua/databricks_agent.py`: bounded screenshot/JSON-action loop for the synthetic GTK desktop.
- `src/vera_cua/groq.py`: dependency-free Groq Chat Completions client.
- `src/vera_cua/groq_agent.py`: Qwen vision/function-calling loop routed through the local HCU controller.
- `src/vera_cua/windows_uia.py`: exact-title Windows UIA window selection, bounded accessibility observations, screenshots, and editable-control actions.
- `src/vera_cua/windows_agent.py`: Groq tool-calling controller for the native Windows pilot.
- `src/vera_cua/conditions.py`: matched task-memory views for the four planned experiment arms.
- `src/vera_cua/journal.py`: append-only JSONL run journal.
- `src/vera_cua/events.py`: JSONL-ready experiment event records.
- `examples/ledger_policy_demo.py`: illustrative, non-desktop example.
- `examples/experiment_arm_demo.py`: shows the arm contexts and checks that evaluator-only evidence is excluded.
- `protocol/`: protocol and task-label specifications.
- `protocol/task_annotation.schema.json`: task strata, safety declarations, requirement labels, and evaluator checks.
- `data/task_annotations.json`: one synthetic example annotation; benchmark tasks can be added after access and release pinning.
- `scripts/validate_annotations.py`: standard-library structure and cross-reference validator for task annotations.
- `data/`: permitted task annotations only; do not commit benchmark assets unless their license permits it.
- `outputs/`: experiment run outputs; do not place credentials or personal data here.

## Integration status

1. Ledger core and pre-action policy gate: implemented as a transparent, uncalibrated baseline.
2. HCU MCP client and guarded executor: implemented; a synthetic GTK task passed in an isolated container.
3. OSWorld V2.1 checkout and HCU overlay: pinned/installed; Python lock environment is installed except the host FFmpeg bundle.
4. Annotation schema and synthetic example: implemented; full OSWorld task annotations await authorized asset access and human review.
5. Official OSWorld evaluation: blocked on gated task/asset access, critically low C: storage and insufficient D: storage, and Docker integration for the Linux runner.
6. Model adapters: Databricks Gemma 3 12B and Groq Qwen 3.8 27B run the Linux synthetic pilot; Groq also has a native Windows UIA path limited to one exact visible window and editable controls. The Windows path sends that selected window's screenshot and accessibility text to Groq, gates edits on Arm D, and verifies the expected text with a separate local UIA readback.

See `environment/README.md` for machine setup, pinned components, exact Databricks/Groq model-run commands, Windows CUA setup and use, and current benchmark prerequisites. Visual model runners need credentials configured locally; no credentials belong in Git. See `protocol/implementation_status.md` for the implementation sequence and limitations.
