export const RUNTIME_PROTOCOL_VERSION = 1 as const

export type RuntimeMethod = "runtime.health" | "windows.list"
export type RuntimeStatus = "ready" | "degraded" | "shutting_down"
export type RunStatus = "queued" | "running" | "paused" | "awaiting_approval" | "completed" | "failed" | "stopped"

export type RuntimeRequest = {
  protocolVersion: typeof RUNTIME_PROTOCOL_VERSION
  kind: "request"
  requestId: string
  method: RuntimeMethod
  params: Record<string, never>
}

export type RuntimeHealth = {
  status: "ready" | "degraded" | "shutting_down"
  runtimeVersion: string
  platform: "windows" | "linux" | "macos" | "other"
  desktopControlEnabled: boolean
}

export type WindowSummary = {
  title: string
  handle: number
  processId: number | null
}

export type RuntimeResult = RuntimeHealth | { windows: WindowSummary[] }

export type RuntimeError = {
  code: string
  message: string
}

export type RuntimeResponse =
  | {
      protocolVersion: typeof RUNTIME_PROTOCOL_VERSION
      kind: "response"
      requestId: string | null
      ok: true
      result: RuntimeResult
    }
  | {
      protocolVersion: typeof RUNTIME_PROTOCOL_VERSION
      kind: "response"
      requestId: string | null
      ok: false
      error: RuntimeError
    }

type RuntimeEventEnvelope<T extends string, P> = {
  protocolVersion: typeof RUNTIME_PROTOCOL_VERSION
  kind: "event"
  eventId: string
  eventType: T
  emittedAt: string
  payload: P
}

export type RuntimeEvent =
  | RuntimeEventEnvelope<"runtime.status", { status: RuntimeStatus }>
  | RuntimeEventEnvelope<"run.updated", { runId: string; status: RunStatus }>
  | RuntimeEventEnvelope<"approval.required", { runId: string; approvalId: string; summary: string }>
  | RuntimeEventEnvelope<"error", { code: string; message: string; requestId: string | null }>

export function createRuntimeRequest(method: RuntimeMethod): RuntimeRequest {
  return {
    protocolVersion: RUNTIME_PROTOCOL_VERSION,
    kind: "request",
    requestId: `ui-${crypto.randomUUID()}`,
    method,
    params: {},
  }
}
