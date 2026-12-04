# Implementation Plan

This plan is intentionally split into reviewable vertical slices. Every slice ends with tests before its changes are committed and pushed. A release is not called production-ready until all release gates are complete.

## Milestones and tasks

### M0 — Product and architecture (complete)

- [x] Define first supported user/platform, core journeys, safety boundaries, and release gate in `docs/product/PRODUCT_SPEC.md`.
- [x] Research current Tauri, shadcn/Vite, Windows UIA, sidecar packaging, and OS credential storage docs; record choices and sources in `docs/architecture/ARCHITECTURE.md`.
- [x] Divide remaining build into this plan.

### M1 — Desktop shell and responsive product UI

- [x] **1.1 Scaffold**: add Vite React TypeScript and Tauri 2 under `apps/desktop`; record JavaScript and Rust lockfiles.
  - Check: frontend production build, Rust `cargo check`, and Tauri development shell opened successfully.
- [x] **1.2 Design system**: initialize shadcn/ui Base UI, define warm light surfaces with a forest-green accent, readable type hierarchy, focus styles, and reduced-motion behavior.
  - Check: shadcn Button, Card, Badge, Textarea, Dialog, Separator, and Tooltip components generated; TypeScript build passes.
- [x] **1.3 Responsive app shell**: overview, navigation, status header, and layouts for 360 px / tablet / desktop.
  - Check: Playwright CLI found no horizontal overflow at 360, 768, or 1440 px; mobile navigation opens and closes.
- [x] **1.4 Initial setup views**: task draft, run setup dialog, connection cards, settings, and explicit preview/unavailable states using no live data.
  - Check: Playwright CLI verified task draft, provider setup dialog, Connections, Settings, Runs, mobile navigation, and no horizontal overflow at 360/768/1440 px. The frontend production build passes; desktop control and provider setup remain disabled until the runtime milestones are implemented.

### M2 — Desktop host and runtime protocol

- [x] **2.1 Contract**: define versioned request/event JSON schemas and TypeScript types for status, windows, runs, approvals, and errors.
  - Check: Python schema tests and Rust protocol tests consume shared fixtures; TypeScript protocol definitions compile; reject invalid versions, unknown fields, and oversized frames.
- [ ] **2.2 Tauri host**: configure minimal commands, strict CSP/capabilities, window identity, and release/dev configuration.
  - Check: capability test, Tauri `cargo test`, verify remote content and unlisted IPC commands are unavailable.
- [x] **2.3 Python JSONL service**: stdio request loop, typed dispatcher, bounded output, request correlation, graceful shutdown and restart behavior.
  - Check: protocol unit tests, malformed-line/size/duplicate/unknown-request cases, process failure tests.
- [ ] **2.4 Sidecar supervisor**: spawn/bundle runtime, health handshake, event streaming, shutdown timeout, crash recovery with no action replay.
  - Check: packaged/dev sidecar smoke tests; killed-child recovery.

### M3 — Windows observation and safe actions

- [ ] **3.1 Read-only window discovery**: enumerate top-level visible windows without reading their contents; allow user to explicitly select one.
  - Check: test app windows, duplicate titles, hidden/minimized/closed targets, and process changes.
- [ ] **3.2 Scoped observation**: capture the selected window only; bound UIA tree depth/text/bytes; redact passwords and sensitive control types; show preview/data-sharing notice.
  - Check: synthetic fixture app, secret-field redaction, crop/DPI/occlusion cases, no background capture.
- [ ] **3.3 Fresh selector/action provider**: typed actions using stable UIA element identifiers; re-resolve target and selector before actions; disallow coordinate-only guessing by default.
  - Check: stale/reused handles, ambiguous elements, unsupported controls, locked session errors.
- [ ] **3.4 Safety gate and approvals**: classify action effects; stop high-risk actions pending human review; backend-enforced denial, stop, timeout, and explicit resume.
  - Check: property-based policy tests and red-team cases for prompt injection, window switching, and race conditions.
- [ ] **3.5 Independent verification**: observe after each action and compare task-specific expected state; do not equate tool success with goal success.
  - Check: correct, incorrect, partial, delayed, and ambiguous outcomes.

### M4 — Providers, secrets, runs, and audit

- [ ] **4.1 Provider contracts**: common interface for Groq and Databricks; strict function/schema parsing, retry/timeouts, bounded image input, and telemetry.
  - Check: mocked response fixtures, malformed output, rate-limit/network timeout, no real key required.
- [ ] **4.2 Secret storage**: save/delete/test credentials through Windows Credential Locker; only return `configured` status to UI.
  - Check: key never appears in renderer response, process arguments, logs, exception text, or Git diff.
- [ ] **4.3 Persistence**: SQLite schema/migrations, run lifecycle, redacted append-only event records, retention and export.
  - Check: transaction/crash recovery, migration, deletion, export-redaction tests.
- [ ] **4.4 Full run UI integration**: connect screens to actual host/runtime; provider setup, target selection, preview, approvals, history, and errors.
  - Check: end-to-end deterministic demo and one controlled user-owned test app.

### M5 — Reliability, release, and evaluation

- [ ] **5.1 Accessibility/responsive audit**: keyboard, screen reader labels, focus trap/restore, zoom, reduced motion, contrast, 360 px through desktop.
  - Check: automated axe scan plus manual keyboard/screen-reader walk-through.
- [ ] **5.2 End-to-end and security suite**: test target isolation, prompt injection in UI, approval token replay, model data egress, sidecar crash, and accidental secret capture.
  - Check: deterministic CI suite; Windows interactive runner for UIA cases; explicit unsupported/failed outcomes.
- [ ] **5.3 Packaging**: PyInstaller sidecar, Windows installer, clean install/upgrade/uninstall, versioned database migration.
  - Check: clean Windows VM install/run/uninstall; no external Python/Node requirement.
- [ ] **5.4 Signing and release operations**: sign binary/installer; pin SBOM/dependencies; configure trusted update source and rollback; publish privacy and support docs.
  - Check: signature verification, reproducible build metadata, update/rollback test. Do not publish until signing credentials and release channel are configured.
- [ ] **5.5 Benchmark/evaluation**: define synthetic task suite, UIA coverage strata, completion/verification/safety metrics, ablations for VERA ledger/gate, and report failure cases.
  - Check: run outputs are redacted and reproducible; compare baseline and proposed architecture on the same tasks.

## Current execution status

M0 and M1 are complete. M2.1 and M2.3 are complete with the shared protocol, Python JSONL service, strict Rust types, and process-level health/EOF tests. M2.2 and M2.4 remain in progress: the native host now starts the runtime, lists visible windows, sanitizes the child environment, and ships a tested NSIS package. A killed-child test confirms the failed request is not replayed and an explicit runtime start recovers. A navigation guard now restricts the webview to the bundled app origin and the exact Vite dev origin in debug builds; live navigation and capability boundary checks remain. M2.4 unsolicited event streaming, M3 observation/actions, M4 providers/secrets/persistence, and M5 release gates remain incomplete. The existing Python research prototype is retained but is not itself a production application.

The Windows observation adapter and local-preview path are partially implemented: the runtime issues opaque IDs for enumerated visible targets, binds each ID to an HWND and process ID, rechecks native visibility/minimized state and process identity before use, and returns only bounded UIA text after an explicit local-preview request. UIA traversal is bounded by depth, node count, and UTF-8 output size; sensitive fields are redacted again at runtime serialization; screenshots remain disabled on this path. The packaged host's Windows resource lookup has been corrected to resolve the sidecar from Tauri's `resources` subdirectory, with tests that exercise both that layout and a health handshake through the bundled executable. A killed-child host test confirms failure without request replay and recovery on explicit start. The Python suite passes 35 tests, Rust tests pass 16 cases, the frontend production build passes, and a fresh NSIS install plus the installed sidecar health check pass. The packaged app opens, but its final window-selection/preview click-through remains unverified: the latest live fixture run could not take foreground focus while the packaged app was open. M3.1 and M3.2 remain in progress until live UIA validation succeeds and DPI, occlusion, and broader app-provider cases are covered.

## Push policy

Commit and push each completed, tested implementation slice to `origin/main`. Never commit provider credentials, screenshots from real user windows, logs containing private UI text, or generated benchmark assets without license review.
