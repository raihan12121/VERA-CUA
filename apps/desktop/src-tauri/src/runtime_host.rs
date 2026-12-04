//! Supervised local runtime process owned by the native host.

use crate::protocol::{
    MAX_FRAME_BYTES, MessageKind, PROTOCOL_VERSION, RuntimeMethod, RuntimeRequest, RuntimeResponse,
};
use std::env;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, mpsc};
use std::thread;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager};

const REQUEST_TIMEOUT: Duration = Duration::from_secs(10);
const SHUTDOWN_TIMEOUT: Duration = Duration::from_secs(2);
static REQUEST_SEQUENCE: AtomicU64 = AtomicU64::new(1);

#[derive(Clone, Default)]
pub struct RuntimeHost {
    process: Arc<Mutex<Option<RuntimeProcess>>>,
}

impl RuntimeHost {
    pub fn start(&self, app: &AppHandle) -> Result<RuntimeResponse, String> {
        self.start_with(|| RuntimeProcess::spawn(app))
    }

    fn start_with(
        &self,
        spawn: impl FnOnce() -> Result<RuntimeProcess, &'static str>,
    ) -> Result<RuntimeResponse, String> {
        let mut guard = self.process.lock().map_err(|_| "runtime_lock_failed")?;
        let is_running = guard
            .as_mut()
            .is_some_and(|runtime| matches!(runtime.child.try_wait(), Ok(None)));
        if !is_running {
            *guard = None;
            *guard = Some(spawn().map_err(str::to_owned)?);
        }
        let request = internal_request(RuntimeMethod::Health);
        let result = guard
            .as_mut()
            .expect("runtime is initialized")
            .exchange(&request);
        if result.is_err() {
            *guard = None;
        }
        result.map_err(str::to_owned)
    }

    pub fn call(&self, request: RuntimeRequest) -> Result<RuntimeResponse, String> {
        request.validate().map_err(str::to_owned)?;
        let mut guard = self.process.lock().map_err(|_| "runtime_lock_failed")?;
        let runtime = guard.as_mut().ok_or("runtime_not_started")?;
        let response = runtime.exchange(&request);
        if response.is_err() {
            *guard = None;
        }
        response.map_err(str::to_owned)
    }

    pub fn stop(&self) -> Result<(), String> {
        let mut guard = self.process.lock().map_err(|_| "runtime_lock_failed")?;
        if let Some(mut runtime) = guard.take() {
            runtime.shutdown();
        }
        Ok(())
    }
}

struct RuntimeProcess {
    child: Child,
    stdin: Option<ChildStdin>,
    responses: mpsc::Receiver<Result<Vec<u8>, &'static str>>,
}

impl RuntimeProcess {
    fn spawn(app: &AppHandle) -> Result<Self, &'static str> {
        Self::spawn_command(runtime_command(app)?)
    }

    fn spawn_command(mut command: Command) -> Result<Self, &'static str> {
        command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }

        let mut child = command.spawn().map_err(|_| "runtime_start_failed")?;
        let stdin = child.stdin.take().ok_or("runtime_pipe_failed")?;
        let stdout = child.stdout.take().ok_or("runtime_pipe_failed")?;
        let stderr = child.stderr.take().ok_or("runtime_pipe_failed")?;

        let (sender, responses) = mpsc::sync_channel(8);
        thread::Builder::new()
            .name("vera-runtime-stdout".to_owned())
            .spawn(move || read_responses(stdout, sender))
            .map_err(|_| "runtime_reader_start_failed")?;
        // Drain stderr without logging it; subprocess diagnostics may contain user data.
        thread::Builder::new()
            .name("vera-runtime-stderr".to_owned())
            .spawn(move || {
                let mut reader = stderr;
                let _ = io::copy(&mut reader, &mut io::sink());
            })
            .map_err(|_| "runtime_reader_start_failed")?;

        Ok(Self {
            child,
            stdin: Some(stdin),
            responses,
        })
    }

    fn shutdown(&mut self) {
        // Closing stdin lets the JSONL service drain and exit before we force-stop it.
        self.stdin.take();
        let deadline = Instant::now() + SHUTDOWN_TIMEOUT;
        loop {
            match self.child.try_wait() {
                Ok(Some(_)) => return,
                Ok(None) if Instant::now() < deadline => thread::sleep(Duration::from_millis(25)),
                Ok(None) | Err(_) => break,
            }
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }

    fn exchange(&mut self, request: &RuntimeRequest) -> Result<RuntimeResponse, &'static str> {
        let mut frame = serde_json::to_vec(request).map_err(|_| "invalid_runtime_request")?;
        if frame.len() + 1 > MAX_FRAME_BYTES {
            return Err("runtime_request_too_large");
        }
        frame.push(b'\n');
        let stdin = self.stdin.as_mut().ok_or("runtime_stopped")?;
        stdin
            .write_all(&frame)
            .map_err(|_| "runtime_write_failed")?;
        stdin.flush().map_err(|_| "runtime_write_failed")?;

        let frame =
            self.responses
                .recv_timeout(REQUEST_TIMEOUT)
                .map_err(|error| match error {
                    mpsc::RecvTimeoutError::Timeout => "runtime_timeout",
                    mpsc::RecvTimeoutError::Disconnected => "runtime_exited",
                })??;
        let response: RuntimeResponse =
            serde_json::from_slice(&frame).map_err(|_| "invalid_runtime_response")?;
        response
            .validate_for(&request.request_id)
            .map_err(|_| "invalid_runtime_response")?;
        Ok(response)
    }
}

impl Drop for RuntimeProcess {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn runtime_command(app: &AppHandle) -> Result<Command, &'static str> {
    let mut command;
    let mut source_root = None;
    if cfg!(debug_assertions) {
        let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let project_root = manifest
            .ancestors()
            .nth(3)
            .ok_or("runtime_project_path_missing")?;
        let project_python = project_root
            .join(".venv")
            .join("Scripts")
            .join("python.exe");
        let python = env::var_os("VERA_RUNTIME_PYTHON")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                if project_python.is_file() {
                    project_python
                } else {
                    PathBuf::from("python")
                }
            });
        command = Command::new(python);
        command
            .args(["-m", "vera_cua.runtime"])
            .current_dir(project_root);
        source_root = Some(project_root.join("src"));
    } else {
        let resource_dir = app
            .path()
            .resource_dir()
            .map_err(|_| "runtime_resource_path_missing")?;
        let executable = bundled_runtime_path(resource_dir)?;
        command = Command::new(executable);
    }
    sanitize_runtime_environment(&mut command, source_root)?;
    Ok(command)
}

fn bundled_runtime_path(resource_dir: PathBuf) -> Result<PathBuf, &'static str> {
    // Windows resource_dir is the directory containing the main executable. Tauri bundles
    // configured resource files below a `resources` subdirectory on Windows installers.
    let candidates = [
        resource_dir.join("resources").join("vera-runtime.exe"),
        resource_dir.join("vera-runtime.exe"),
    ];
    candidates
        .into_iter()
        .find(|candidate| candidate.is_file())
        .ok_or("runtime_package_missing")
}

fn python_path(source_root: PathBuf) -> Result<std::ffi::OsString, &'static str> {
    env::join_paths([source_root]).map_err(|_| "runtime_python_path_invalid")
}

fn sanitize_runtime_environment(
    command: &mut Command,
    source_root: Option<PathBuf>,
) -> Result<(), &'static str> {
    // Runtime calls are local-only at this stage. In particular, don't inherit provider keys,
    // Python import overrides, proxies, or arbitrary shell environment values.
    command.env_clear();
    for name in [
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "LOCALAPPDATA",
        "USERPROFILE",
        "APPDATA",
    ] {
        if let Some(value) = env::var_os(name) {
            command.env(name, value);
        }
    }
    if let Some(source_root) = source_root {
        command.env("PYTHONPATH", python_path(source_root)?);
    }
    Ok(())
}

fn internal_request(method: RuntimeMethod) -> RuntimeRequest {
    RuntimeRequest {
        protocol_version: PROTOCOL_VERSION,
        kind: MessageKind::Request,
        request_id: format!(
            "host-{}-{}",
            std::process::id(),
            REQUEST_SEQUENCE.fetch_add(1, Ordering::Relaxed)
        ),
        method,
        params: Default::default(),
    }
}

fn read_responses<R: Read>(reader: R, sender: mpsc::SyncSender<Result<Vec<u8>, &'static str>>) {
    let mut reader = BufReader::new(reader);
    loop {
        match read_bounded_line(&mut reader) {
            Ok(Some(frame)) => {
                if sender.send(Ok(frame)).is_err() {
                    return;
                }
            }
            Ok(None) => {
                let _ = sender.send(Err("runtime_exited"));
                return;
            }
            Err(error) => {
                let _ = sender.send(Err(error));
                return;
            }
        }
    }
}

fn read_bounded_line(reader: &mut impl BufRead) -> Result<Option<Vec<u8>>, &'static str> {
    let mut frame = Vec::new();
    loop {
        let available = reader.fill_buf().map_err(|_| "runtime_read_failed")?;
        if available.is_empty() {
            return if frame.is_empty() {
                Ok(None)
            } else {
                Err("runtime_invalid_frame")
            };
        }
        let newline = available.iter().position(|byte| *byte == b'\n');
        let count = newline.map_or(available.len(), |index| index + 1);
        if frame.len() + count > MAX_FRAME_BYTES {
            reader.consume(count);
            while newline.is_none() {
                let available = reader.fill_buf().map_err(|_| "runtime_read_failed")?;
                if available.is_empty() {
                    break;
                }
                let newline = available.iter().position(|byte| *byte == b'\n');
                let consumed = newline.map_or(available.len(), |index| index + 1);
                reader.consume(consumed);
                if newline.is_some() {
                    break;
                }
            }
            return Err("runtime_response_too_large");
        }
        frame.extend_from_slice(&available[..count]);
        reader.consume(count);
        if newline.is_some() {
            frame.pop();
            if frame.last() == Some(&b'\r') {
                frame.pop();
            }
            return Ok(Some(frame));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn python_runtime_command() -> Command {
        let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let project_root = manifest
            .ancestors()
            .nth(3)
            .expect("crate lives below the project root");
        let python = env::var_os("VERA_RUNTIME_PYTHON")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                #[cfg(windows)]
                let project_python = project_root
                    .join(".venv")
                    .join("Scripts")
                    .join("python.exe");
                #[cfg(not(windows))]
                let project_python = project_root.join(".venv").join("bin").join("python");

                if project_python.is_file() {
                    project_python
                } else {
                    PathBuf::from("python")
                }
            });
        let mut command = Command::new(python);
        command
            .args(["-m", "vera_cua.runtime"])
            .current_dir(project_root);
        sanitize_runtime_environment(&mut command, Some(project_root.join("src"))).unwrap();
        command
    }

    #[test]
    fn bounded_reader_accepts_one_frame_and_keeps_next_frame() {
        let mut input = Cursor::new(b"{\"ok\":true}\r\n{}\n".to_vec());
        assert_eq!(
            read_bounded_line(&mut input).unwrap(),
            Some(b"{\"ok\":true}".to_vec())
        );
        assert_eq!(read_bounded_line(&mut input).unwrap(), Some(b"{}".to_vec()));
    }

    #[test]
    fn bounded_reader_rejects_oversized_frames_without_allocating_them() {
        let mut bytes = vec![b'x'; MAX_FRAME_BYTES + 20];
        bytes.extend_from_slice(b"\n{}\n");
        let mut input = Cursor::new(bytes);
        assert_eq!(
            read_bounded_line(&mut input),
            Err("runtime_response_too_large")
        );
        assert_eq!(read_bounded_line(&mut input).unwrap(), Some(b"{}".to_vec()));
    }

    #[test]
    fn resolves_runtime_from_tauri_windows_resources_directory() {
        let root = env::temp_dir().join(format!(
            "vera-runtime-resource-test-{}-{}",
            std::process::id(),
            REQUEST_SEQUENCE.fetch_add(1, Ordering::Relaxed)
        ));
        let resources = root.join("resources");
        std::fs::create_dir_all(&resources).expect("resource test directory should be created");
        let expected = resources.join("vera-runtime.exe");
        std::fs::write(&expected, b"test-runtime").expect("test runtime should be created");

        assert_eq!(bundled_runtime_path(root.clone()).unwrap(), expected);

        std::fs::remove_dir_all(root).expect("resource test directory should be removed");
    }

    #[test]
    fn resolves_flat_runtime_resource_as_a_compatibility_fallback() {
        let root = env::temp_dir().join(format!(
            "vera-runtime-flat-test-{}-{}",
            std::process::id(),
            REQUEST_SEQUENCE.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir_all(&root).expect("resource test directory should be created");
        let expected = root.join("vera-runtime.exe");
        std::fs::write(&expected, b"test-runtime").expect("test runtime should be created");

        assert_eq!(bundled_runtime_path(root.clone()).unwrap(), expected);

        std::fs::remove_dir_all(root).expect("resource test directory should be removed");
    }

    #[test]
    fn supervised_python_runtime_healthchecks_and_exits_on_eof() {
        let mut runtime =
            RuntimeProcess::spawn_command(python_runtime_command()).expect("runtime should start");
        let response = runtime
            .exchange(&internal_request(RuntimeMethod::Health))
            .expect("runtime health handshake should validate");
        assert!(response.ok);
        assert!(matches!(
            response.result,
            Some(crate::protocol::RuntimeResult::Health(_))
        ));

        runtime.shutdown();
        assert!(
            runtime.child.try_wait().unwrap().is_some(),
            "runtime should exit after stdin closes"
        );
    }

    #[test]
    fn killed_sidecar_fails_inflight_request_and_explicit_start_recovers() {
        let host = RuntimeHost::default();
        let first_health = host
            .start_with(|| RuntimeProcess::spawn_command(python_runtime_command()))
            .expect("initial runtime should start");
        assert!(first_health.ok);

        {
            let mut guard = host.process.lock().unwrap();
            let runtime = guard.as_mut().expect("runtime should remain supervised");
            runtime.child.kill().expect("test child should be killed");
            runtime.child.wait().expect("test child should exit");
        }

        let failed_request = host.call(internal_request(RuntimeMethod::ListWindows));
        assert!(
            failed_request.is_err(),
            "the failed request must not be replayed"
        );

        let recovered_health = host
            .start_with(|| RuntimeProcess::spawn_command(python_runtime_command()))
            .expect("an explicit start should launch a fresh runtime");
        assert!(recovered_health.ok);
        host.stop().expect("recovered runtime should stop cleanly");
    }

    #[cfg(windows)]
    #[test]
    fn bundled_windows_runtime_healthchecks_through_tauri_resource_layout() {
        let resource_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let executable = bundled_runtime_path(resource_dir)
            .expect("bundled runtime should resolve from the Tauri resources directory");
        let mut command = Command::new(executable);
        sanitize_runtime_environment(&mut command, None).unwrap();

        let mut runtime =
            RuntimeProcess::spawn_command(command).expect("bundled runtime should start");
        let response = runtime
            .exchange(&internal_request(RuntimeMethod::Health))
            .expect("bundled runtime health handshake should validate");
        assert!(response.ok);
        assert!(matches!(
            response.result,
            Some(crate::protocol::RuntimeResult::Health(_))
        ));

        runtime.shutdown();
        assert!(
            runtime.child.try_wait().unwrap().is_some(),
            "bundled runtime should exit after stdin closes"
        );
    }

    #[test]
    fn runtime_environment_does_not_inherit_provider_credentials() {
        let mut command = Command::new("python");
        command
            .env("GROQ_API_KEY", "credential-marker")
            .env("DATABRICKS_TOKEN", "credential-marker");
        sanitize_runtime_environment(&mut command, Some(PathBuf::from("src"))).unwrap();

        let names = command
            .get_envs()
            .filter_map(|(name, _)| name.to_str())
            .collect::<Vec<_>>();
        assert!(!names.contains(&"GROQ_API_KEY"));
        assert!(!names.contains(&"DATABRICKS_TOKEN"));
        assert!(names.contains(&"PATH"));
        assert!(names.contains(&"PYTHONPATH"));
    }
}
