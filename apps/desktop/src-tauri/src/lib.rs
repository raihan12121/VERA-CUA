mod protocol;
mod runtime_host;

use protocol::{RuntimeRequest, RuntimeResponse};
use runtime_host::RuntimeHost;
use tauri::{AppHandle, State, Url};

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(RuntimeHost::default())
        .plugin(
            tauri::plugin::Builder::<tauri::Wry, ()>::new("navigation-guard")
                .on_navigation(|_, url| is_allowed_navigation(url, cfg!(debug_assertions)))
                .build(),
        )
        .invoke_handler(tauri::generate_handler![
            runtime_start,
            runtime_call,
            runtime_stop
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

fn is_allowed_navigation(url: &Url, allow_dev_server: bool) -> bool {
    let is_tauri_asset_origin = (url.scheme() == "tauri" && url.host_str() == Some("localhost"))
        || (url.scheme() == "http" && url.host_str() == Some("tauri.localhost"));
    let is_dev_server = allow_dev_server
        && url.scheme() == "http"
        && url.host_str() == Some("localhost")
        && url.port() == Some(1420);
    is_tauri_asset_origin || is_dev_server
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

#[cfg(test)]
mod tests {
    use super::is_allowed_navigation;
    use tauri::Url;

    #[test]
    fn navigation_guard_allows_only_application_origin_and_explicit_dev_server() {
        let app_origin = Url::parse("http://tauri.localhost/").unwrap();
        let tauri_scheme = Url::parse("tauri://localhost/").unwrap();
        let dev_server = Url::parse("http://localhost:1420/").unwrap();
        let wrong_dev_port = Url::parse("http://localhost:1421/").unwrap();
        let remote = Url::parse("https://example.com/").unwrap();

        assert!(is_allowed_navigation(&app_origin, false));
        assert!(is_allowed_navigation(&tauri_scheme, false));
        assert!(!is_allowed_navigation(&dev_server, false));
        assert!(is_allowed_navigation(&dev_server, true));
        assert!(!is_allowed_navigation(&wrong_dev_port, true));
        assert!(!is_allowed_navigation(&remote, true));
    }
}
