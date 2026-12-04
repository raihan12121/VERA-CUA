mod protocol;
mod runtime_host;

use protocol::{RuntimeRequest, RuntimeResponse};
use runtime_host::RuntimeHost;
use tauri::{AppHandle, State};

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(RuntimeHost::default())
        .invoke_handler(tauri::generate_handler![
            runtime_start,
            runtime_call,
            runtime_stop
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

#[tauri::command]
async fn runtime_start(
    app: AppHandle,
    host: State<'_, RuntimeHost>,
) -> Result<RuntimeResponse, String> {
    let host = host.inner().clone();
    tauri::async_runtime::spawn_blocking(move || host.start(&app))
        .await
        .map_err(|_| "runtime_task_failed".to_owned())?
}

#[tauri::command]
async fn runtime_call(
    request: RuntimeRequest,
    host: State<'_, RuntimeHost>,
) -> Result<RuntimeResponse, String> {
    let host = host.inner().clone();
    tauri::async_runtime::spawn_blocking(move || host.call(request))
        .await
        .map_err(|_| "runtime_task_failed".to_owned())?
}

#[tauri::command]
async fn runtime_stop(host: State<'_, RuntimeHost>) -> Result<(), String> {
    let host = host.inner().clone();
    tauri::async_runtime::spawn_blocking(move || host.stop())
        .await
        .map_err(|_| "runtime_task_failed".to_owned())?
}
