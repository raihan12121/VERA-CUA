export const RUNTIME_PROTOCOL_VERSION = 1 as const

export type RuntimeMethod = "runtime.health" | "windows.list" | "windows.observe"
export type RuntimeStatus = "ready" | "degraded" | "shutting_down"
export type RunStatus = "queued" | "running" | "paused" | "awaiting_approval" | "completed" | "failed" | "stopped"

type RuntimeRequestBase = {
  protocolVersion: typeof RUNTIME_PROTOCOL_VERSION
  kind: "request"
  requestId: string
}

export type RuntimeRequest =
  | (RuntimeRequestBase & {
      method: "runtime.health" | "windows.list"
      params: Record<string, never>
    })
  | (RuntimeRequestBase & {
      method: "windows.observe"
      params: { windowId: string }
    })

export type RuntimeHealth = {
  status: "ready" | "degraded" | "shutting_down"
  runtimeVersion: string
  platform: "windows" | "linux" | "macos" | "other"
  desktopControlEnabled: boolean
}

export type WindowSummary = {
  windowId: string | null
  title: string
  processId: number | null
}

export type WindowObservationControl = {
  ref: string
  controlType: string
  name: string
  automationId: string
  enabled: boolean
  bounds: string
  value: string
  sensitive: boolean
}

export type WindowObservation = {
  observationId: string
  title: string
  accessibilityText: string
  controls: WindowObservationControl[]
}

export type RuntimeResult = RuntimeHealth | { windows: WindowSummary[] } | WindowObservation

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

export function createRuntimeRequest(method: "runtime.health" | "windows.list"): RuntimeRequest
export function createRuntimeRequest(
  method: "windows.observe",
  params: { windowId: string },
): RuntimeRequest
export function createRuntimeRequest(
  method: RuntimeMethod,
  params?: { windowId: string },
): RuntimeRequest {
  const requestId = `ui-${crypto.randomUUID()}`
  if (method === "windows.observe") {
    if (!params) throw new Error("Window observation requires a selected target ID.")
    return {
      protocolVersion: RUNTIME_PROTOCOL_VERSION,
      kind: "request",
      requestId,
      method,
      params,
    }
  }
  return {
    protocolVersion: RUNTIME_PROTOCOL_VERSION,
    kind: "request",
    requestId,
    method,
    params: {},
  }
}
