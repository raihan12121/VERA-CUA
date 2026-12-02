# Implementation status and next execution steps

## Research goal

Build a reproducible harness-level study of whether a provenance-tagged task ledger with ledger-conditioned verification improves requirement compliance and task completion in long-horizon desktop work over matched ordinary-history and flat-checklist controls. The hypotheses and outcome definitions are in [research_question.md](research_question.md). The complete execution plan is in the workspace-level [RESEARCH_EXECUTION_PLAN.md](../../RESEARCH_EXECUTION_PLAN.md).

## Implemented and exercised

- Typed requirements, goals versus constraints, revision-scoped evidence and verification records, provenance checks, and versioned ledger serialization. Revising a requirement invalidates old evidence for agent context and current verification. Evaluator-only writes do not change the version exposed to the agent.
- Transparent verification-selection policy and pre-action gate, with append-only JSONL event journal.
- Linux stdio MCP client and guarded HCU executor.
- A/B/C/D task-memory projections and a shared action-dispatch layer: A/B/C use baseline dispatch; D runs the verification gate before dispatch. A fake-client demo confirms the comparison and never touches a live desktop.
- A flat checklist state is independent of ledger evidence, and checklist completion resets when the user revises that requirement.
- Pinned OSWorld-V2.1 checkout and HCU overlay; OSWorld Python environment installed except its host FFmpeg bundle.
- Isolated Docker desktop with Xvfb, Openbox, AT-SPI, and a synthetic GTK task.
- End-to-end synthetic run: screenshot, accessibility observation, policy-gated reversible click, fresh accessibility readback, and independent requirement verification. The runner saves a sanitized summary, ledger, and JSONL event log without saving screenshots.
- Research question and outcome definitions; machine-specific environment notes and repeatable commands.
- Task-annotation schema and a dependency-free validator; one safe synthetic task annotation links a user goal to an evaluator-only accessibility readback.

The synthetic run is an integration smoke check only. It is not benchmark evidence and does not establish effectiveness, novelty, calibration, or general safety.

## Execution sequence

### Step 1 — Freeze the question and outcomes

Done for the initial protocol draft. Have an independent reader check whether the outcome definitions classify sample cases consistently before final preregistration.

### Step 2 — Complete prior-art audit and novelty gate

Use the existing literature review as the starting point. Verify primary papers, appendices, code, benchmark protocol, and the closest TaskVM, CASEL, and HCU mechanisms. Produce a dated matrix and novelty memo. Reframe the contribution as a controlled empirical finding if no method gap remains. Do not claim novelty based on title search alone.

### Step 3 — Resolve benchmark prerequisites

The OSWorld-V2.1 source and most Python dependencies are ready. Before official runs, obtain authorized gated-data access, provision enough disk for the matching V2.1 assets and guest image, restore working Docker access from the Linux runner, and verify the exact release manifest. At the last check on 2026-11-30 02:56 +06:00, C: had about 29 MB free and D: about 12.6 GB. The Hugging Face account is not authenticated. Do not attempt the large downloads yet.

### Step 4 — Implement all matched experiment arms

The arm-memory projections, shared HCU action-dispatch seam, Databricks and Groq Chat Completions adapters, and bounded visual-agent loops are implemented. Databricks Gemma 3 12B uses constrained JSON actions; Groq Qwen 3.8 27B uses native local function calls. Both send screenshots and accessibility observations, validate refs locally, and dispatch through the shared executor. The Docker runner is ready for a synthetic pilot when a fresh credential is supplied locally. Live model paths and A/B/C/D parity still need to be exercised; C and D must receive byte-identical ledger context, with only D enabling the gate.

### Step 5 — Build independent task labels and evaluators

The schema and validator are in place, with only the synthetic example populated. Select a small permitted benchmark subset. For each task, map every user requirement to an evaluator rule; separate goals from constraints; annotate ambiguity and late-arriving information; double-review subjective annotations. Keep evaluator-only application state out of agent context.

### Step 6 — Pilot only after infrastructure is available

Start with a few safe tasks and repeated runs in A/B/D; include C if feasible. Inspect disagreements, baseline failures, ledger updates, evaluator leakage, policy pauses, and costs. The pilot is for feasibility and protocol refinement, not final efficacy claims.

### Step 7 — Freeze protocol and run the main study

Choose model ID, decoding settings, model/tool budgets, task list, reset procedure, repeat count, and analysis before final runs. Randomize arm order where practical. Preserve configs and sanitized JSONL logs. Report infrastructure failures and rerun rules.

### Step 8 — Analyze, ablate, and write

Use paired task-level analysis, confidence intervals, cost/latency, false completion, requirement misses, unsafe attempts, clarification, and recovery outcomes. Run the predeclared ablations. Verify every paper claim against raw logs and primary literature.

## Current limitations and blockers

- The policy is a hand-written, uncalibrated rule baseline; it is not a learned risk estimator or safety guarantee.
- The HCU execution gate is a harness integration seam. Any caller that bypasses the guarded executor can bypass the policy; the prototype is not a security boundary.
- Only one synthetic reversible action has been exercised. No OSWorld score, model result, or cost estimate exists.
- Hugging Face gated assets are unavailable without account access, and local disk is insufficient for the matching full benchmark setup.
- WSL's Docker Desktop CLI is present but the daemon socket is unavailable; Docker runs from Windows PowerShell.
- Groq Qwen 3.8 27B is selected for the next visual pilot because the available Groq screen lists it for both vision and tool use. No live Groq call has been made because no `GROQ_API_KEY` is configured locally. Credentials must remain outside the repository, logs, command history, and run outputs.
- The literature novelty gate and experiment-arm parity remain open.
