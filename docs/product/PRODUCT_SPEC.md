# VERA CUA Harness Product Spec

## Goal

Build a local Windows desktop application that lets a person submit a task to a computer-use agent, choose exactly which application window it may inspect, review and control the run, approve sensitive steps, and inspect a verifiable activity record afterward.

The product is a harness around model-driven desktop automation. It must make the target, observations, proposed actions, policy decisions, user approvals, and verification results visible. It must not imply that a language model is a security boundary or that a successful click proves the user's goal was achieved.

## Primary user and first supported environment

- Primary user: an individual researcher or developer running experiments on their own Windows workstation.
- Initial platform: Windows 11, interactive signed-in desktop, one local user session.
- Initial target support: visible top-level windows with usable Windows UI Automation (UIA) providers; screenshot grounding is an optional observation channel, not a replacement for structured controls.
- Initial model providers: existing Groq and Databricks adapters, with provider configuration kept local.
- Run mode: one foreground desktop workflow at a time. Runs start paused until the user chooses a target and reviews the task and safety settings.

## Main user journeys

1. **Connect a model**: choose a supported provider, enter a key in a native settings form, save it in Windows Credential Locker, and verify connectivity without revealing the key again.
2. **Prepare a run**: write a task, select one exact window, choose the provider/model and autonomy mode, see what data leaves the computer, and start only after reviewing the summary.
3. **Observe and control**: see a fresh target-window capture, the current plan/action, UIA evidence, run events, and status; pause, resume, stop, or approve/deny gated actions.
4. **Verify and review**: compare the requested outcome with independent local readback, inspect the evidence trail, and export a redacted run record.
5. **Recover**: after model, desktop, or sidecar failure, keep the run record, show the last known state, and require an explicit resume rather than silently replaying an action.

## Product behavior requirements

- Clearly distinguish a suggested action from an executed action and an observed outcome from a verified outcome.
- Bind every observation and action to a selected window handle and a short-lived observation revision. Refresh the observation before acting when the UI changes or a selector becomes stale.
- Keep all actions behind a backend policy gate. UI controls can request actions but cannot bypass policy.
- Support a read-only / preview mode and a stop control available throughout an active run.
- Require user approval for actions classified as sensitive or consequential. Denial must stop or replan without executing the denied action.
- Show which data is sent to the selected remote model. Never send screenshots or UI text before the user starts a run, and never persist images by default.
- Store provider secrets only in the Windows credential store. The frontend must never receive the stored secret after save.
- Persist run metadata and redacted events locally. Do not log credentials, raw authorization headers, full screenshots, or unredacted text by default.
- Provide a deterministic demo mode using an app owned by this repository, with no external model or real account access.
- Support keyboard navigation, accessible labels/focus, reduced-motion preferences, and layouts that work from 360 px wide to desktop widths.

## Non-goals for the first release

- Cloud orchestration, shared workspaces, remote desktop, multi-user access, browser-hosted local control, and unattended background operation.
- Universal support for every Windows application or inaccessible canvas. Such controls will be reported as unsupported rather than guessed at.
- Claiming formal safety, zero prompt-injection risk, benchmark superiority, or production reliability before measured evidence exists.
- Automatically running destructive, financial, credential, or external communication workflows.

## Acceptance bar for calling a release production-ready

The product is not production-ready until the Windows release can be installed and removed cleanly; credentials stay in OS storage; target scoping, approvals, stop, resume, and audit behavior pass adversarial tests; supported target-app workflows pass repeatable end-to-end tests; UI is keyboard/screen-reader usable and responsive; failures are recoverable; dependencies and installers are pinned and scanned; and release signing/update behavior is documented. Completion is a measured release gate, not a label for an early prototype.
