import { useState, type ReactNode } from "react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import {
  Activity, ArrowRight, Check, ChevronDown, ChevronRight, CircleHelp, Clock3,
  Database, Eye, FileCheck2, FileKey2, Fingerprint, Laptop, LockKeyhole, Menu,
  Monitor, MousePointer2, Plus, Settings2, Shield, ShieldCheck, Sparkles, X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Separator } from "@/components/ui/separator";
import { Textarea } from "@/components/ui/textarea";
import { createRuntimeRequest, type RuntimeHealth, type RuntimeResponse, type WindowObservation, type WindowSummary } from "@/lib/runtimeProtocol";
import "./App.css";

type Page = "Workbench" | "Runs" | "Connections" | "Settings";
type SetupKind = "run" | "provider" | "runtime" | "window";
function errorMessage(error: unknown, fallback: string) {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === "string" && error.trim()) return error;
  if (error && typeof error === "object" && "message" in error && typeof error.message === "string") return error.message;
  return fallback;
}
const navigation: { label: Page; icon: typeof Activity }[] = [
  { label: "Workbench", icon: Laptop }, { label: "Runs", icon: Activity },
  { label: "Connections", icon: Database }, { label: "Settings", icon: Settings2 },
];

function Brand() {
  return <div className="brand-lockup"><div className="brand-mark" aria-hidden="true"><span /><span /><span /></div><div className="brand-name"><b>VERA</b><span>COMPUTER USE</span></div></div>;
}
function StatusBadge({ children = "Offline" }: { children?: string }) {
  return <Badge variant="outline" className="status-badge"><span className="status-dot" />{children}</Badge>;
}
function App() {
  const [page, setPage] = useState<Page>("Workbench");
  const [navOpen, setNavOpen] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [setupKind, setSetupKind] = useState<SetupKind>("run");
  const [task, setTask] = useState("");
  const [runtimeHealth, setRuntimeHealth] = useState<RuntimeHealth | null>(null);
  const [runtimeBusy, setRuntimeBusy] = useState(false);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);
  const [windows, setWindows] = useState<WindowSummary[]>([]);
  const [selectedWindow, setSelectedWindow] = useState<WindowSummary | null>(null);
  const [windowObservation, setWindowObservation] = useState<WindowObservation | null>(null);
  function navigate(next: Page) { setPage(next); setNavOpen(false); }
  function openSetup(kind: SetupKind) { setRuntimeError(null); setSetupKind(kind); setDialogOpen(true); }
  async function connectRuntime() {
    if (!isTauri()) { setRuntimeError("Open the installed Windows desktop app to connect its local runtime."); return; }
    setRuntimeBusy(true); setRuntimeError(null);
    try {
      const response = await invoke<RuntimeResponse>("runtime_start");
      if (!response.ok || !response.result || !("platform" in response.result)) throw new Error(response.ok ? "The runtime returned an unexpected health response." : response.error.message);
      setRuntimeHealth(response.result);
    } catch (error) { setRuntimeHealth(null); setWindows([]); setSelectedWindow(null); setWindowObservation(null); setRuntimeError(errorMessage(error, "Could not connect to the local runtime.")); }
    finally { setRuntimeBusy(false); }
  }
  async function loadWindows() {
    if (!isTauri()) { setRuntimeError("Window discovery is available from the installed Windows desktop app."); return; }
    setRuntimeBusy(true); setRuntimeError(null);
    try {
      const response = await invoke<RuntimeResponse>("runtime_call", { request: createRuntimeRequest("windows.list") });
      if (!response.ok || !response.result || !("windows" in response.result)) throw new Error(response.ok ? "The runtime returned an unexpected window list." : response.error.message);
      setWindows(response.result.windows);
      if (selectedWindow && !response.result.windows.some((window) => window.windowId === selectedWindow.windowId)) {
        setSelectedWindow(null);
        setWindowObservation(null);
      }
    } catch (error) { setRuntimeHealth(null); setWindows([]); setSelectedWindow(null); setWindowObservation(null); setRuntimeError(error instanceof Error ? error.message : "Could not list visible windows."); }
    finally { setRuntimeBusy(false); }
  }
  async function previewSelectedWindow() {
    if (!isTauri()) { setRuntimeError("Window preview is available from the installed Windows desktop app."); return; }
    if (!selectedWindow?.windowId) { setRuntimeError("Refresh the window list and select a supported target first."); return; }
    setRuntimeBusy(true); setRuntimeError(null);
    try {
      const response = await invoke<RuntimeResponse>("runtime_call", {
        request: createRuntimeRequest("windows.observe", { windowId: selectedWindow.windowId }),
      });
      if (!response.ok || !response.result || !("accessibilityText" in response.result)) {
        throw new Error(response.ok ? "The runtime returned an unexpected observation." : response.error.message);
      }
      setWindowObservation(response.result);
    } catch (error) {
      setWindowObservation(null);
      setRuntimeError(error instanceof Error ? error.message : "Could not preview the selected window.");
    } finally { setRuntimeBusy(false); }
  }
  async function disconnectRuntime() {
    if (!isTauri()) return;
    setRuntimeBusy(true); setRuntimeError(null);
    try { await invoke("runtime_stop"); setRuntimeHealth(null); setWindows([]); setSelectedWindow(null); setWindowObservation(null); }
    catch (error) { setRuntimeError(error instanceof Error ? error.message : "Could not stop the local runtime."); }
    finally { setRuntimeBusy(false); }
  }

  return <div className="app-shell">
    {navOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setNavOpen(false)} />}
    <aside className={"sidebar " + (navOpen ? "sidebar-open" : "")} aria-label="Application sidebar">
      <div className="sidebar-head"><Brand /><Button variant="ghost" size="icon" className="mobile-close" aria-label="Close navigation" onClick={() => setNavOpen(false)}><X /></Button></div>
      <div className="workspace-choice"><div className="workspace-avatar"><Fingerprint size={16} /></div><div className="workspace-copy"><b>My workspace</b><span>This device</span></div><ChevronDown size={14} /></div>
      <p className="sidebar-label">WORKSPACE</p>
      <nav className="sidebar-nav" aria-label="Main navigation">{navigation.map(({ label, icon: Icon }) => <button key={label} className={"nav-link " + (page === label ? "nav-link-active" : "")} onClick={() => navigate(label)} aria-current={page === label ? "page" : undefined}><Icon size={17} strokeWidth={1.8} /><span>{label}</span>{label === "Runs" && <span className="nav-count">0</span>}</button>)}</nav>
      <div className="sidebar-bottom">
        <div className="sidebar-runtime"><div className="runtime-symbol"><Monitor size={16} /></div><div className="sidebar-runtime-copy"><b>Desktop runtime</b><span>{runtimeHealth ? "Connected · Windows" : "Not connected"}</span></div><span className={runtimeHealth ? "online-indicator" : "offline-indicator"} aria-label={runtimeHealth ? "Online" : "Offline"} /></div>
        <Button variant="outline" className="runtime-setup-button" onClick={() => openSetup("runtime")}>{runtimeHealth ? "Runtime settings" : "Connect this device"} <ArrowRight size={14} /></Button>
        <Separator />
        <div className="sidebar-account"><div className="account-avatar">R</div><div><b>Research workspace</b><span>Local session</span></div><CircleHelp size={16} aria-hidden="true" /></div>
      </div>
    </aside>
    <main className="main-area">
      <header className="topbar">
        <div className="topbar-left"><Button variant="ghost" size="icon" className="mobile-menu" aria-label="Open navigation" onClick={() => setNavOpen(true)}><Menu /></Button><div className="breadcrumbs"><span>My workspace</span><ChevronRight size={14} /><b>{page}</b></div></div>
        <div className="topbar-right"><div className="topbar-runtime"><span className={runtimeHealth ? "status-dot status-dot-online" : "status-dot"} />Local runtime {runtimeHealth ? "connected" : "offline"}</div><span className="topbar-divider" /><Button variant="ghost" size="icon" aria-label="Help and setup" onClick={() => navigate("Settings")}><CircleHelp /></Button><div className="topbar-profile">R</div></div>
      </header>
      <div className="preview-strip" role="status"><span className="preview-strip-icon"><LockKeyhole size={14} /></span><p><b>{runtimeHealth ? "Local runtime connected" : "Design preview"}</b><span>{runtimeHealth ? "Window text is read only when you request a local preview. Nothing is sent to a model." : "No desktop content is read until you connect the local runtime."}</span></p><Badge variant="outline" className="preview-label">{runtimeHealth ? "LOCAL PREVIEW" : "INTERFACE ONLY"}</Badge></div>
      <div className="page-wrap">
        {page === "Workbench" && <WorkbenchPage task={task} setTask={setTask} onReview={() => openSetup("run")} onGoRuns={() => navigate("Runs")} selectedWindow={selectedWindow} windowObservation={windowObservation} runtimeBusy={runtimeBusy} runtimeConnected={!!runtimeHealth} onPreviewWindow={previewSelectedWindow} onChooseWindow={() => openSetup("window")} />}
        {page === "Runs" && <RunsPage />}
        {page === "Connections" && <ConnectionsPage onConfigure={() => openSetup("provider")} />}
        {page === "Settings" && <SettingsPage onRuntime={() => openSetup("runtime")} runtimeConnected={!!runtimeHealth} />}
      </div>
    </main>
    <Dialog open={dialogOpen} onOpenChange={setDialogOpen}><DialogContent className="setup-dialog">
      <DialogHeader><div className="dialog-icon"><ShieldCheck size={19} /></div><DialogTitle>{dialogTitle(setupKind)}</DialogTitle><DialogDescription>{dialogDescription(setupKind)}</DialogDescription></DialogHeader>
      {setupKind === "run" && task.trim() && <div className="task-summary"><span>YOUR TASK</span><p>{task}</p></div>}
      {setupKind === "window" ? <div className="runtime-window-list" aria-live="polite">
        <Button variant="outline" disabled={runtimeBusy || !runtimeHealth} onClick={loadWindows}>{runtimeBusy ? "Reading windows…" : "Refresh visible windows"}</Button>
        {windows.length === 0 ? <p className="runtime-empty">{runtimeHealth ? "No supported visible windows loaded. Refresh to check again." : "Connect the local runtime before listing windows."}</p> : windows.map((window, index) => <button type="button" key={window.windowId ?? `${window.title}-${index}`} className="runtime-window-option" disabled={!window.windowId} onClick={() => { setSelectedWindow(window); setWindowObservation(null); setRuntimeError(null); setDialogOpen(false); }}><Monitor size={16} /><span><b>{window.title}</b><small>{window.windowId ? `Target ${index + 1} · Process ${window.processId}` : "Cannot bind a safe target identity"}</small></span><ArrowRight size={15} /></button>)}
      </div> : <div className="setup-steps"><SetupStep number="01" title="Choose the desktop runtime" detail={runtimeHealth ? `${runtimeHealth.platform} · ${runtimeHealth.runtimeVersion}` : "Not connected"} icon={Monitor} /><SetupStep number="02" title="Select one app window" detail={selectedWindow?.title ?? (runtimeHealth ? "Ready to select" : "Unavailable until runtime setup")} icon={Eye} /><SetupStep number="03" title="Choose a model provider" detail="No provider configured" icon={FileKey2} /></div>}
      {runtimeError && <p className="runtime-error" role="alert">{runtimeError}</p>}
      <div className="dialog-privacy"><LockKeyhole size={15} /><span>{runtimeHealth ? "This stage reads visible window titles only. It does not capture screenshots or perform actions." : "The runtime starts only after you connect it. No screenshots or actions are enabled."}</span></div>
      <DialogFooter><Button variant="outline" onClick={() => setDialogOpen(false)}>Close</Button>{setupKind === "runtime" ? <>{runtimeHealth && <Button variant="outline" disabled={runtimeBusy} onClick={disconnectRuntime}>Disconnect</Button>}<Button className="dialog-primary" disabled={runtimeBusy} onClick={connectRuntime}>{runtimeBusy ? "Connecting…" : runtimeHealth ? "Reconnect runtime" : "Connect runtime"}<ArrowRight size={15} /></Button></> : <Button className="dialog-primary" onClick={() => { setDialogOpen(false); navigate(setupKind === "provider" ? "Connections" : setupKind === "window" ? "Workbench" : "Settings"); }}>{setupKind === "provider" ? "View connections" : setupKind === "window" ? "Back to workbench" : "View setup steps"}<ArrowRight size={15} /></Button>}</DialogFooter>
    </DialogContent></Dialog>
  </div>;
}

function dialogTitle(kind: SetupKind) { return kind === "run" ? "Review your task setup" : kind === "provider" ? "Connect a model provider" : kind === "window" ? "Choose a desktop window" : "Set up desktop access"; }
function dialogDescription(kind: SetupKind) {
  if (kind === "run") return "A run needs a connected desktop runtime, one selected window, and a model provider.";
  if (kind === "provider") return "Provider setup is not active in this interface preview. No key will be requested here.";
  if (kind === "window") return "Choose one titled, visible app window on this device. Window contents are not read in this step.";
  return "The Windows runtime discovers and controls app windows. It is not connected yet.";
}
function SetupStep({ number, title, detail, icon: Icon }: { number: string; title: string; detail: string; icon: typeof Monitor }) {
  return <div className="setup-step"><span className="step-number">{number}</span><div className="step-icon"><Icon size={16} /></div><div className="step-copy"><b>{title}</b><span>{detail}</span></div><span className="step-status" /></div>;
}
function PageTitle({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode }) {
  return <div className="page-title"><div><span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}

function WorkbenchPage({ task, setTask, onReview, onGoRuns, selectedWindow, windowObservation, runtimeBusy, runtimeConnected, onPreviewWindow, onChooseWindow }: { task: string; setTask: (value: string) => void; onReview: () => void; onGoRuns: () => void; selectedWindow: WindowSummary | null; windowObservation: WindowObservation | null; runtimeBusy: boolean; runtimeConnected: boolean; onPreviewWindow: () => void; onChooseWindow: () => void }) {
  return <>
    <PageTitle eyebrow="WORKSPACE / OVERVIEW" title="Workbench" description="Set up a task, choose its target window, and review the run before it starts." action={<Button className="new-task-shortcut" onClick={() => document.getElementById("task-prompt")?.focus()}><Plus size={16} />New task</Button>} />
    <div className="workbench-grid">
      <div className="workbench-main">
        <Card className="task-card"><CardHeader className="task-card-heading"><div className="task-title-mark"><Sparkles size={17} /></div><div><CardTitle>Start with a task</CardTitle><CardDescription>Describe the outcome you want. You stay in control of the run.</CardDescription></div><Badge variant="outline" className="draft-tag">DRAFT</Badge></CardHeader>
          <CardContent className="task-card-content">
            <label className="field-label" htmlFor="task-prompt">Task instructions</label>
            <Textarea id="task-prompt" value={task} onChange={(event) => setTask(event.currentTarget.value)} placeholder="What should the agent accomplish? Be specific about the result you want." maxLength={1200} className="task-prompt" />
            <div className="task-meta"><span><LockKeyhole size={13} /> Draft remains in this screen</span><span>{task.length} / 1200</span></div>
            <Separator className="task-divider" />
            <div className="task-options">
              <button type="button" className="option-control" disabled={!runtimeConnected} onClick={onChooseWindow} aria-label="Choose a target window"><span className="option-icon"><Monitor size={16} /></span><span className="option-copy"><small>TARGET WINDOW</small><b>{selectedWindow?.title ?? "Choose a window"}</b><em>{runtimeConnected ? "Visible windows on this device" : "Runtime offline"}</em></span><ChevronDown size={15} /></button>
              <button type="button" className="option-control" disabled aria-label="Model provider not configured"><span className="option-icon option-model"><Sparkles size={16} /></span><span className="option-copy"><small>MODEL</small><b>Select provider</b><em>Not configured</em></span><ChevronDown size={15} /></button>
            </div>
            <div className="task-submit-row"><span className="supervision-note"><Shield size={15} /><span><b>Supervised mode</b><small>Actions pause for review</small></span></span><Button className="review-run-button" disabled={!task.trim()} onClick={onReview}>Review setup <ArrowRight size={15} /></Button></div>
          </CardContent>
        </Card>
        <section className="recent-section" aria-labelledby="recent-runs-title"><div className="section-heading"><div><h2 id="recent-runs-title">Recent runs</h2><p>Run history appears here after you complete a task.</p></div><Button variant="ghost" className="section-link" onClick={onGoRuns}>All runs <ArrowRight size={14} /></Button></div>
          <Card className="empty-runs"><div className="empty-runs-icon"><FileCheck2 size={19} /></div><h3>Your run history starts here</h3><p>Completed tasks will include the action timeline and verification evidence.</p><Button variant="outline" size="sm" onClick={onGoRuns}>Open run history <ArrowRight size={14} /></Button></Card>
        </section>
      </div>
      <aside className="workbench-side" aria-label="Desktop and safety status">
        <Card className="desktop-card"><CardHeader className="desktop-card-heading"><div><CardTitle>Desktop preview</CardTitle><CardDescription>Selected app window</CardDescription></div><StatusBadge>{windowObservation ? "Preview ready" : selectedWindow ? "Selected" : "Offline"}</StatusBadge></CardHeader>
          <CardContent className="desktop-card-content"><div className="screen-stage"><div className="screen-topbar"><span /><span /><span /><div>{selectedWindow ? "LOCAL ACCESSIBILITY PREVIEW" : "NO WINDOW SELECTED"}</div></div><div className="screen-empty"><div className="screen-empty-icon"><Monitor size={22} /></div><b>{selectedWindow ? (windowObservation ? "Accessible content loaded" : "Window selected" ) : "Choose a window to begin"}</b><span>{selectedWindow ? "No screenshot is captured. Preview text stays on this device." : "Window contents remain unread until you request a preview."}</span></div><div className="screen-stand" /></div>
            <div className="desktop-caption"><span className="desktop-caption-icon"><Eye size={14} /></span><p><b>{selectedWindow ? (windowObservation ? `Preview · ${windowObservation.title}` : "Window selected") : "Window-scoped preview"}</b><span>{selectedWindow ? "Accessibility text is read locally when you preview." : "Choose a window to configure the target."}</span></p></div>
            <div className="desktop-preview-actions"><Button variant="outline" className="choose-window-button" disabled={!runtimeConnected} onClick={onChooseWindow}>{runtimeConnected ? "Choose visible window" : "Connect runtime to choose a window"}</Button><Button className="preview-window-button" disabled={!runtimeConnected || !selectedWindow?.windowId || runtimeBusy} onClick={onPreviewWindow}>{runtimeBusy ? "Reading…" : windowObservation ? "Refresh local preview" : "Preview contents locally"}</Button></div>
            {windowObservation && <section className="accessibility-preview" aria-label="Selected window accessibility text"><div><b>Accessible text</b><span>{windowObservation.controls.length} controls · local only</span></div><pre>{windowObservation.accessibilityText}</pre><small>This preview is not sent to a model and is not saved.</small></section>}
          </CardContent>
        </Card>
        <Card className="safety-card"><CardHeader className="safety-card-heading"><span className="safety-heading-icon"><ShieldCheck size={17} /></span><div><CardTitle>Run guardrails</CardTitle><CardDescription>Supervised workflow defaults</CardDescription></div><span className="planned-pill">PLANNED</span></CardHeader>
          <CardContent className="guardrail-list"><Guardrail icon={Monitor} title="One selected window" text="Actions stay scoped to your chosen app." /><Guardrail icon={MousePointer2} title="Review sensitive actions" text="Consequential steps pause for your approval." /><Guardrail icon={Check} title="Verify each outcome" text="The run checks results after acting." /></CardContent></Card>
        <div className="privacy-footnote"><LockKeyhole size={14} /><span>Window text is read only after you request a local preview.</span></div>
      </aside>
    </div>
  </>;
}
function Guardrail({ icon: Icon, title, text }: { icon: typeof Monitor; title: string; text: string }) {
  return <div className="guardrail"><span className="guardrail-icon"><Icon size={15} /></span><div><b>{title}</b><span>{text}</span></div><Check size={14} className="guardrail-check" /></div>;
}
function RunsPage() {
  return <><PageTitle eyebrow="ACTIVITY" title="Runs" description="Review task progress, approvals, and verification evidence." action={<Button disabled><Plus size={15} />New task</Button>} /><Card className="page-empty"><div className="page-empty-icon"><Clock3 size={20} /></div><h2>No runs yet</h2><p>When you start a task, its full timeline and verified result will be available here.</p></Card></>;
}
function ConnectionsPage({ onConfigure }: { onConfigure: () => void }) {
  return <><PageTitle eyebrow="INTEGRATIONS" title="Connections" description="Configure a model and link the local desktop runtime." /><div className="connection-grid"><ConnectionCard icon={Sparkles} title="Groq" description="Vision and tool-calling models" onConfigure={onConfigure} /><ConnectionCard icon={Database} title="Databricks" description="Unity AI Gateway endpoint" onConfigure={onConfigure} /><ConnectionCard icon={Monitor} title="Windows runtime" description="Window discovery and UI Automation" onConfigure={onConfigure} /></div><div className="credentials-note"><LockKeyhole size={16} /><div><b>Credentials stay outside the interface</b><span>The desktop app will use Windows Credential Locker. This preview does not request or store API keys.</span></div></div></>;
}
function ConnectionCard({ icon: Icon, title, description, onConfigure }: { icon: typeof Sparkles; title: string; description: string; onConfigure: () => void }) {
  return <Card className="connection-card"><div className="connection-card-top"><span className="connection-icon"><Icon size={19} /></span><StatusBadge /></div><h2>{title}</h2><p>{description}</p><div className="connection-card-bottom"><span>Not connected</span><Button variant="outline" size="sm" onClick={onConfigure}>Setup details <ArrowRight size={14} /></Button></div></Card>;
}
function SettingsPage({ onRuntime, runtimeConnected }: { onRuntime: () => void; runtimeConnected: boolean }) {
  return <><PageTitle eyebrow="PREFERENCES" title="Settings" description="Desktop runtime, privacy, and supervised-run behavior." /><div className="settings-layout"><Card className="settings-panel"><CardHeader><CardTitle>Desktop access</CardTitle><CardDescription>Connect the local service before choosing windows.</CardDescription></CardHeader><CardContent className="settings-items"><SettingsItem icon={Monitor} title="Windows runtime" detail={runtimeConnected ? "Connected · window titles only; observation is not enabled." : "Offline · the runtime is not connected."} action={<Button variant="outline" size="sm" onClick={onRuntime}>{runtimeConnected ? "Runtime status" : "Connect"}</Button>} /><Separator /><SettingsItem icon={LockKeyhole} title="Credential storage" detail="Windows Credential Locker integration is planned." action={<Badge variant="outline">Unavailable</Badge>} /><Separator /><SettingsItem icon={ShieldCheck} title="Action approvals" detail="Backend-enforced approvals will be configured here." action={<Badge variant="outline">Unavailable</Badge>} /></CardContent></Card><Card className="privacy-panel"><span className="privacy-panel-icon"><Fingerprint size={19} /></span><h2>Privacy by default</h2><p>Window discovery reads visible top-level window titles only. Screenshot observation and desktop actions are not enabled in this build.</p><div className="privacy-points"><span><Check size={14} /> No background capture</span><span><Check size={14} /> Keys never shown again after saving</span><span><Check size={14} /> Redacted run history</span></div></Card></div></>;
}
function SettingsItem({ icon: Icon, title, detail, action }: { icon: typeof Monitor; title: string; detail: string; action: ReactNode }) {
  return <div className="settings-item"><span className="settings-item-icon"><Icon size={16} /></span><div><b>{title}</b><span>{detail}</span></div>{action}</div>;
}
export default App;
