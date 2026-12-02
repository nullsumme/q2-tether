//! The Tauri shell: opens the core in the app data folder, exposes it to the web UI as commands and events
//! runs the desktop player (emitting `player:state`), and runs the background loop that watches
//! paired Q2s, keeps the library in step with its folders (`watch`) and keeps Q2-Tether itself up to date (`update`).

mod commands;
mod dialogs;
mod state;
mod update;
mod watch;

use tauri::{Emitter, Manager};

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()))
        .init();
    tauri::Builder::default()
        .setup(|app| {
            let dir = app.path().app_data_dir()?;
            let handle = app.handle().clone();
            let st = state::AppState::open(dir.clone(), move |s| {
                let _ = handle.emit("player:state", s);
            })?;
            // Cover art: the cache, and folder art next to the music.
            let scope = app.asset_protocol_scope();
            scope.allow_directory(dir.join("art"), true)?;
            for f in st.lib.folders()? {
                scope.allow_directory(&f.path, true)?;
            }
            app.manage(st);
            app.manage(watch::FolderWatch::start(app.handle()));
            state::spawn_background(app.handle().clone());
            app.manage(update::Updater::new());
            update::spawn(app.handle().clone());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::app_info,
            commands::settings_get,
            commands::settings_set,
            commands::update_state,
            commands::update_check,
            commands::update_install,
            commands::update_restart,
            commands::library_folders,
            commands::library_add_folder,
            commands::library_remove_folder,
            commands::library_scan,
            commands::library_albums,
            commands::library_album,
            commands::library_artists,
            commands::library_artist_albums,
            commands::library_tracks,
            commands::library_playlists,
            commands::library_playlist_create,
            commands::library_playlist_set_tracks,
            commands::library_playlist_rename,
            commands::library_playlist_delete,
            commands::library_import_m3u,
            commands::library_set_on_device,
            commands::podcasts_shows,
            commands::podcasts_subscribe,
            commands::podcasts_unsubscribe,
            commands::podcasts_episodes,
            commands::podcasts_set_rules,
            commands::podcasts_set_played,
            commands::podcasts_refresh,
            commands::devices_list,
            commands::devices_discover,
            commands::devices_hello,
            commands::devices_pair_start,
            commands::devices_pair_finish,
            commands::devices_status,
            commands::devices_set_active,
            commands::devices_forget,
            commands::devices_rename,
            commands::devices_journal,
            commands::devices_usb_cards,
            commands::devices_plan,
            commands::devices_sync,
            commands::devices_sync_cancel,
            commands::firmware_check,
            commands::firmware_install,
            commands::firmware_install_cancel,
            commands::firmware_copy_to_card,
            commands::player_state,
            commands::player_play_album,
            commands::player_play_playlist,
            commands::player_play_tracks,
            commands::player_play_episode,
            commands::player_toggle,
            commands::player_pause,
            commands::player_resume,
            commands::player_stop,
            commands::player_next,
            commands::player_previous,
            commands::player_seek,
            commands::player_set_volume,
            commands::player_set_shuffle,
            commands::player_set_repeat,
            commands::player_jump,
            commands::player_queue,
            commands::player_devices,
            commands::player_set_device,
            dialogs::dialog_open,
        ])
        .build(tauri::generate_context!())
        .expect("error while running Q2-Tether")
        .run(|app, event| {
            // An update downloaded and not restarted for goes in as the app quits.
            if let tauri::RunEvent::Exit = event
                && let Err(e) = app.state::<update::Updater>().apply()
            {
                tracing::warn!("update at quit: {e}");
            }
        });
}
