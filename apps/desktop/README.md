# VERA CUA Harness Desktop

Windows desktop shell for the VERA CUA Harness. This first milestone provides a responsive shadcn/ui interface and the Tauri application boundary. The desktop runtime, model provider configuration, and live window controls are still being implemented; the UI labels this state as a preview and does not collect screenshots or window text.

## Run the interface

Requirements: Node.js, pnpm, Rust MSVC toolchain, Windows SDK, and WebView2 Runtime.

```powershell
pnpm install --frozen-lockfile
pnpm tauri dev
```

## Validate a frontend production build

```powershell
pnpm build
```

## Architecture

- React, TypeScript, Vite, Tailwind CSS 4, and shadcn/ui Base UI components.
- Tauri 2 with a restrictive CSP and no frontend-granted system capabilities in this UI-only milestone.
- Planned backend: a supervised Python sidecar communicating over a versioned JSON Lines protocol; never expose computer control through an unauthenticated local HTTP server.

See [`../../docs/architecture/ARCHITECTURE.md`](../../docs/architecture/ARCHITECTURE.md) and [`../../docs/IMPLEMENTATION_PLAN.md`](../../docs/IMPLEMENTATION_PLAN.md).
