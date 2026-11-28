//! The native file pickers the UI needs (adding a music folder, importing an M3U file).

use serde::Deserialize;

/// A file type filter: `{name: "Playlists", extensions: ["m3u", "m3u8"]}`.
#[derive(Deserialize)]
pub struct Filter {
    name: String,
    extensions: Vec<String>,
}

/// Shows the system's open panel; answers the chosen path, or `null` when the user cancelled.
#[tauri::command(rename_all = "snake_case")]
pub async fn dialog_open(directory: bool, title: Option<String>, filters: Option<Vec<Filter>>) -> Option<String> {
    let mut d = rfd::AsyncFileDialog::new();
    if let Some(t) = title {
        d = d.set_title(t);
    }
    for f in filters.unwrap_or_default() {
        d = d.add_filter(f.name, &f.extensions);
    }
    let picked = if directory { d.pick_folder().await } else { d.pick_file().await };
    picked.map(|h| h.path().display().to_string())
}
