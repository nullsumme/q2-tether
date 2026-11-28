//! The Tauri shell: wires `tether-core` to the web UI through commands and events (see `docs/app-api.md`).

use serde::Serialize;
use tauri::Manager;

#[derive(Serialize)]
struct AppInfo {
    version: &'static str,
    data_dir: String,
}

#[tauri::command]
fn app_info(app: tauri::AppHandle) -> Result<AppInfo, String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
    Ok(AppInfo { version: env!("CARGO_PKG_VERSION"), data_dir: dir.display().to_string() })
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![app_info])
        .run(tauri::generate_context!())
        .expect("error while running Tether Companion");
}
