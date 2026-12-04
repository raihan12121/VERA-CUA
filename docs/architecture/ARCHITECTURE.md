# VERA CUA Harness Architecture

## Chosen stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Desktop host | Tauri 2, Rust | Ships a Windows app with a narrow IPC boundary and avoids exposing a privileged localhost automation server. |
| Frontend | React + TypeScript + Vite | Fast desktop UI iteration, mature TypeScript ecosystem, responsive web layout inside a local WebView. |
| UI components | shadcn/ui with Base UI, Tailwind CSS | Components are copied into the project and remain editable; Base UI is the current shadcn default for new projects. |
| Frontend validation | Zod at IPC boundaries; typed domain contracts | Reject malformed requests and events before they reach controls or the renderer. |
| Desktop automation runtime | Existing Python VERA core, packaged as a supervised Tauri sidecar | Preserves current model adapters, ledger, policy gate, event journal, and Windows UIA prototype while isolating its lifecycle from the renderer. |
| Windows control | UI Automation (initially existing pywinauto UIA adapter); provider interface for future native UIA / screenshot backends | UIA can expose names, roles, patterns, and text for many controls; screenshot grounding covers some visual-only context but cannot reliably reveal hidden semantics. |
| Local history | SQLite in the Python runtime, schema-versioned and stored in app data | Transactional run/event persistence without a server. Persist metadata and redacted events; screenshots are opt-in and short-lived. |
| Secret storage | Windows Credential Locker through the OS credential API (Python keyring is the first adapter) | Keeps provider secrets outside source, browser storage, config files, and logs. |
| Model providers | Existing Groq and Databricks adapters behind a provider interface | Reuse present integrations; add contract tests and strict response parsing before the UI calls them. |
| Tests | pytest/unit tests, mocked UIA/provider contracts, Windows demo-app integration tests, Tauri/WebDriver UI tests | Separate deterministic policy tests from desktop and provider integration tests. |

shadcn supports Vite as a first-class installation path and provides a Base UI component set. Tauri supports packaging Python applications as sidecars. Windows UI Automation is an accessibility interface for programmatic access to most desktop UI elements; support varies by application/provider, so the product must detect and report missing controls rather than assume full coverage. Sources: [shadcn Vite installation](https://ui.shadcn.com/docs/installation/vite), [shadcn Base UI default](https://ui.shadcn.com/docs/changelog/2026-07-base-ui-default), [Tauri sidecars](https://v2.tauri.app/develop/sidecar/), [Microsoft UI Automation overview](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-uiautomationoverview).

## Process and trust boundaries

```text
┌──────────────────────── Tauri desktop process ─────────────────────────┐
│ React renderer (untrusted task text, model output, UIA strings)          │
│   └─ narrow typed invoke/events; no generic shell, filesystem or HTTP    │
│ Rust host (command validation, run lifecycle, capability allowlist)      │
└───────────────────────┬─────────────────────────────────────────────────┘
                        │ private stdio JSON Lines protocol
┌───────────────────────▼─────────────────────────────────────────────────┐
│ Python sidecar (supervised, one active desktop run)                      │
│ Provider adapter → planner → policy/approval gate → scoped UIA driver    │
│    │ model API                           │ Windows desktop UIA            │
│ SQLite redacted events ← verifier ← observed UI                         │
└─────────────────────────────────────────────────────────────────────────┘
                        │
             Windows Credential Locker
```

The renderer and all model/UIA text are untrusted. Rust and Python validate every command and event. The policy gate and selected-window check run in the Python runtime immediately before the driver action; frontend buttons are not security controls. The sidecar protocol is local stdio, not a listening TCP port, which avoids creating a browser-accessible control API. Tauri capabilities and CSP are restrictive and limited to the single bundled window. See [Tauri security](https://v2.tauri.app/security/), [capabilities](https://v2.tauri.app/security/capabilities/), and [CSP](https://v2.tauri.app/security/csp/).

## Run lifecycle

1. Renderer submits `PrepareRun` with task, provider reference, selected window handle, and autonomy mode.
2. Host/runtime validates schema and provider readiness; no screen is captured yet.
3. On explicit start, runtime snapshots only the selected window and emits an observation revision and data-sharing notice.
4. Model proposes a typed action. Runtime validates schema, target binding, action class, revision freshness, and policy decision.
5. If approval is needed, runtime emits an approval request and waits. Stop, deny, timeout, or sidecar loss aborts without replay.
6. If permitted, driver performs one action, then a separate observation/readback verifies expected state.
7. Runtime journals the redacted input, observation reference, policy decision, action result, verification evidence, and timestamps transactionally.
8. UI renders activity, pauses on uncertainty, and reports verified / not verified / blocked distinctly.

## UI information architecture

- **Overview**: clear new-run entry point, connection/runtime health, recent runs, and concise safety status.
- **New run**: task prompt; exact window picker; model/provider; autonomy options; data-sharing summary; final review.
- **Active run**: responsive two/three pane workspace containing selected-window screenshot, action/approval controls, evidence, and timeline. At narrow widths these become stacked panels with sticky pause/stop controls.
- **Run detail**: timeline, policy decisions, evidence, verification, and redacted export.
- **Connections**: model/provider configuration and connectivity check; secret input is write-only after save.
- **Settings**: retention, screenshot policy, approval policy, diagnostics, keyboard help, and app version.

## Key implementation constraints

- Python sidecar communicates only with the Rust host over a versioned newline-delimited JSON protocol. Request and event payloads have size limits, explicit IDs, discriminated schemas, and correlation IDs. Standard error is diagnostics only and is redacted before display.
- The runtime has one desktop-control mutex; only one workflow can inject input at a time. Reads also bind to a chosen window. The UIA adapter must verify handle, process identity, visibility, and freshness before each action.
- The Windows adapter pins pywinauto 0.6.9, its PyPI production/stable release, rather than the newer 1.0.0b1 prerelease. The API remains behind a replaceable provider boundary and is smoke-tested on the supported Windows build environment.
- No free-form shell, PowerShell, process-launch, arbitrary filesystem, clipboard, or network tool is exposed to the model. New tools require a separate threat analysis and test.
- Remote model calls may contain selected-window screenshot and UIA text. The user sees this before starting. App does not claim that remote providers retain no data; provider terms/configuration must be documented.
- Host and runtime reject unsupported action types, stale selector IDs, mismatched target handles, oversized payloads, duplicate request IDs, and replayed approval tokens.

## Operational boundaries

Initial deployment targets Windows 11 x64, a signed-in interactive desktop, and one local user. UAC/secure desktop, locked sessions, elevated windows the app cannot inspect, multi-user session switching, and applications without UIA support are unsupported and must fail with a visible reason. The app does not run as administrator by default.
