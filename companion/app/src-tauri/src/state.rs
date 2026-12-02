//! The app's state (the core's handles, opened in the app data folder), its settings, and the background loop that
//! watches paired Q2s and syncs one that is charging when the user asked for that.

use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager};
use tether_core::db::Db;
use tether_core::device::{DeviceClient, DeviceStore, PendingPairing, Status, discover};
use tether_core::library::Library;
use tether_core::player::{Player, PlayerState};
use tether_core::podcasts::Podcasts;
use tether_core::sync::{self, Context, PlanOptions, SyncEvent, SyncOptions, SyncReport, WifiTarget};
use tether_core::update::Channel;
use tether_core::{Error, Result};
use tokio::sync::Notify;

/// The settings page.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct Settings {
    /// Refresh podcast feeds this often (hours; 0 = only by hand).
    pub podcast_refresh_hours: u32,
    /// The device the library's "on the Q2" badges refer to (default: the first paired one).
    pub active_device: Option<String>,
    /// Q2-Tether's own update channel (default: the one this build came from, else Stable).
    pub update_channel: Channel,
    /// Check, download and offer newer builds of that channel by itself (crate::update).
    pub auto_update: bool,
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            podcast_refresh_hours: 6,
            active_device: None,
            update_channel: crate::update::this_build().channel.unwrap_or(Channel::Stable),
            auto_update: true,
        }
    }
}

pub struct AppState {
    pub db: Arc<Db>,
    pub lib: Library,
    pub pods: Podcasts,
    pub store: Arc<DeviceStore>,
    pub data_dir: PathBuf,
    pub scratch: PathBuf,
    pub pairing: Mutex<Option<PendingPairing>>,
    /// Running syncs by device id, with their cancel flags.
    pub syncs: Mutex<HashMap<String, Arc<AtomicBool>>>,
    /// Running firmware installs (and card copies) by device id, with their cancel flags.
    pub firmware: Mutex<HashMap<String, Arc<AtomicBool>>>,
    /// Devices that answered on the last look (id → status).
    pub online: Mutex<HashMap<String, Status>>,
    /// The desktop player.
    pub player: Player,
    /// Held while a library scan runs: the UI's and the folder watcher's take turns.
    pub scan_lock: Arc<Mutex<()>>,
    /// Wakes the background loop to sync now: something that goes on the Q2 changed.
    pub sync_soon: Arc<Notify>,
    /// Counts those changes: a running sync plans again when it moves ([`Context::changes`]).
    pub changes: AtomicU64,
    /// Q2s whose sync the user paused or cancelled: no automatic sync until they resume it or change something.
    pub held: Mutex<HashSet<String>>,
}

impl AppState {
    /// `on_player_state` gets the player's state on every change and four times a second while playing.
    pub fn open(data_dir: PathBuf, on_player_state: impl Fn(&PlayerState) + Send + 'static) -> Result<AppState> {
        std::fs::create_dir_all(&data_dir)?;
        let db = Arc::new(Db::open(data_dir.join("library.sqlite"))?);
        let lib = Library::new(db.clone(), data_dir.join("art"));
        let pods = Podcasts::new(db.clone(), data_dir.join("podcasts"));
        Ok(AppState {
            player: Player::new(lib.clone(), pods.clone(), on_player_state),
            lib,
            pods,
            store: Arc::new(DeviceStore::open(data_dir.join("devices.json"))?),
            scratch: data_dir.join("scratch"),
            db,
            data_dir,
            pairing: Mutex::new(None),
            syncs: Mutex::new(HashMap::new()),
            firmware: Mutex::new(HashMap::new()),
            online: Mutex::new(HashMap::new()),
            scan_lock: Arc::default(),
            sync_soon: Arc::default(),
            changes: AtomicU64::new(0),
            held: Mutex::default(),
        })
    }

    /// Something that goes on the Q2 changed (a switch, a playlist, a show's rules, the library): synced now.
    pub fn changed(&self) {
        self.held.lock().unwrap().clear();
        self.changes.fetch_add(1, Ordering::Relaxed);
        self.sync_soon.notify_one();
    }

    pub fn settings(&self) -> Result<Settings> {
        Ok(self.db.setting("settings")?.unwrap_or_default())
    }

    /// The device the library's badges refer to.
    pub fn active_device(&self) -> Result<Option<String>> {
        if let Some(d) = self.settings()?.active_device {
            return Ok(Some(d));
        }
        Ok(self.store.devices().first().map(|d| d.device_id.clone()))
    }

    pub fn client(&self, device_id: &str) -> Result<Arc<DeviceClient>> {
        Ok(Arc::new(DeviceClient::new(self.store.clone(), device_id)?))
    }

    /// Reaches a paired Q2: its last address, else whatever address discovery finds it at.
    pub async fn reach(&self, device_id: &str) -> Result<(Arc<DeviceClient>, Status)> {
        let client = self.client(device_id)?;
        let first = match client.status().await {
            Ok(st) => return self.seen(client, st),
            Err(e) => e,
        };
        let found = discover(Duration::from_millis(800)).await?;
        if let Some(f) = found.into_iter().find(|f| f.device_id == device_id) {
            let client = Arc::new(DeviceClient::at(self.store.clone(), device_id, &f.host)?);
            let st = client.status().await?;
            return self.seen(client, st);
        }
        Err(first.into())
    }

    fn seen(&self, client: Arc<DeviceClient>, st: Status) -> Result<(Arc<DeviceClient>, Status)> {
        let name = self.store.get(client.device_id()).map(|d| d.name).unwrap_or_default();
        sync::state::set_status(&self.db, client.device_id(), &name, &st)?;
        self.online.lock().unwrap().insert(client.device_id().to_string(), st.clone());
        Ok((client, st))
    }

    /// Marks a sync of `device_id` as running; `None` if one already is.
    pub fn begin_sync(&self, device_id: &str) -> Option<Arc<AtomicBool>> {
        let mut s = self.syncs.lock().unwrap();
        if s.contains_key(device_id) || self.flashing(device_id) {
            return None;
        }
        let flag = Arc::new(AtomicBool::new(false));
        s.insert(device_id.to_string(), flag.clone());
        Some(flag)
    }

    /// Marks a firmware install on `device_id` as running; `None` if one is, or a sync runs.
    pub fn begin_firmware(&self, device_id: &str) -> Option<Arc<AtomicBool>> {
        let mut f = self.firmware.lock().unwrap();
        if f.contains_key(device_id) || self.syncs.lock().unwrap().contains_key(device_id) {
            return None;
        }
        let flag = Arc::new(AtomicBool::new(false));
        f.insert(device_id.to_string(), flag.clone());
        Some(flag)
    }

    pub fn end_firmware(&self, device_id: &str) {
        self.firmware.lock().unwrap().remove(device_id);
    }

    /// A firmware install runs on it: the background loop leaves it alone.
    pub fn flashing(&self, device_id: &str) -> bool {
        self.firmware.lock().unwrap().contains_key(device_id)
    }

    pub fn cancel_firmware(&self, device_id: &str) -> bool {
        match self.firmware.lock().unwrap().get(device_id) {
            Some(f) => {
                f.store(true, Ordering::Relaxed);
                true
            }
            None => false,
        }
    }

    pub fn end_sync(&self, device_id: &str) {
        self.syncs.lock().unwrap().remove(device_id);
    }

    pub fn cancel_sync(&self, device_id: &str) -> bool {
        match self.syncs.lock().unwrap().get(device_id) {
            Some(f) => {
                f.store(true, Ordering::Relaxed);
                true
            }
            None => false,
        }
    }
}

/// `sync:progress` payload.
#[derive(Clone, Serialize)]
pub struct SyncProgress {
    pub device_id: String,
    pub event: SyncEvent,
}

/// `firmware:progress` payload.
#[derive(Clone, Serialize)]
pub struct FirmwareProgress {
    pub device_id: String,
    pub event: tether_core::firmware::FirmwareEvent,
}

/// `devices:journal` payload: what happened on this Q2 was taken into the library without a sync.
#[derive(Clone, Serialize)]
pub struct DeviceJournal {
    pub device_id: String,
}

/// `devices:status` payload.
#[derive(Clone, Serialize)]
pub struct DeviceSeen {
    pub device_id: String,
    pub online: bool,
    pub status: Option<Status>,
}

/// Runs a whole Wi-Fi sync, emitting `sync:progress`.
pub async fn run_wifi_sync(app: &AppHandle, device_id: &str, opts: SyncOptions) -> Result<SyncReport> {
    Ok(wifi_sync(app, device_id, opts, false).await?.unwrap_or_default())
}

/// A Wi-Fi sync; with `only_if_needed`, first a quiet look (journal, plan) and no sync at all when it would do
/// nothing (`None`), so an automatic sync every minute doesn't show an empty one.
async fn wifi_sync(
    app: &AppHandle,
    device_id: &str,
    opts: SyncOptions,
    only_if_needed: bool,
) -> Result<Option<SyncReport>> {
    let st = app.state::<AppState>();
    let Some(cancel) = st.begin_sync(device_id) else {
        return Err(Error::Invalid("a sync or firmware install of this Q2 is already running".into()));
    };
    let result = async {
        let (client, _) = st.reach(device_id).await?;
        let mut target = WifiTarget::new(client);
        if only_if_needed {
            let quiet = |_: SyncEvent| {};
            let cx = Context {
                lib: &st.lib,
                pods: &st.pods,
                scratch: &st.scratch,
                events: &quiet,
                cancel: &cancel,
                changes: &st.changes,
            };
            let needed = sync::sync_needed(&mut target, &cx, opts).await?;
            if needed.journal_events > 0 {
                let _ = app.emit("devices:journal", DeviceJournal { device_id: device_id.to_string() });
            }
            if !needed.sync {
                return Ok(None);
            }
        }
        let emitter = app.clone();
        let id = device_id.to_string();
        let events = move |event: SyncEvent| {
            let _ = emitter.emit("sync:progress", SyncProgress { device_id: id.clone(), event });
        };
        let cx = Context {
            lib: &st.lib,
            pods: &st.pods,
            scratch: &st.scratch,
            events: &events,
            cancel: &cancel,
            changes: &st.changes,
        };
        sync::sync(&mut target, &cx, opts).await.map(Some)
    }
    .await;
    st.end_sync(device_id);
    result
}

/// Every minute, and right after a change ([`AppState::changed`]): ask each paired Q2 for its status (emitting
/// `devices:status`) and sync one that answers with its card in, removes included, unless its sync was paused. A
/// sync that would do nothing doesn't start. Every `podcast_refresh_hours`: refresh feeds and apply the download
/// rules.
pub fn spawn_background(app: AppHandle) {
    tauri::async_runtime::spawn(async move {
        let mut last_refresh = std::time::Instant::now() - Duration::from_secs(365 * 86_400);
        loop {
            let st = app.state::<AppState>();
            let settings = st.settings().unwrap_or_default();
            let every = Duration::from_secs(u64::from(settings.podcast_refresh_hours) * 3600);
            if settings.podcast_refresh_hours > 0 && last_refresh.elapsed() >= every {
                last_refresh = std::time::Instant::now();
                if let Err(e) = crate::commands::refresh_podcasts(&st).await {
                    tracing::warn!("podcast refresh: {e}");
                }
            }
            for dev in st.store.devices() {
                // An install polls the Q2 itself, and the Q2 goes away while it flashes.
                if st.flashing(&dev.device_id) {
                    continue;
                }
                let seen = st.reach(&dev.device_id).await;
                let status = seen.as_ref().ok().map(|(_, s)| s.clone());
                if status.is_none() {
                    st.online.lock().unwrap().remove(&dev.device_id);
                }
                let _ = app.emit(
                    "devices:status",
                    DeviceSeen { device_id: dev.device_id.clone(), online: status.is_some(), status: status.clone() },
                );
                let busy = st.syncs.lock().unwrap().contains_key(&dev.device_id);
                let held = st.held.lock().unwrap().contains(&dev.device_id);
                if !busy && !held && status.is_some_and(|s| s.card.present) {
                    let opts = SyncOptions { apply_removes: true, plan: PlanOptions::default() };
                    if let Err(e) = wifi_sync(&app, &dev.device_id, opts, true).await {
                        tracing::warn!("auto sync of {}: {e}", dev.device_id);
                    }
                }
            }
            let soon = st.sync_soon.clone();
            tokio::select! {
                _ = tokio::time::sleep(Duration::from_secs(60)) => {}
                _ = soon.notified() => {
                    // Several switches in a row make one sync.
                    tokio::time::sleep(Duration::from_secs(1)).await;
                }
            }
        }
    });
}

/// This computer's name, for the Q2's pairing screen.
pub fn computer_name() -> String {
    #[cfg(target_os = "macos")]
    if let Ok(out) = std::process::Command::new("scutil").args(["--get", "ComputerName"]).output()
        && out.status.success()
    {
        let name = String::from_utf8_lossy(&out.stdout).trim().to_string();
        if !name.is_empty() {
            return name;
        }
    }
    std::env::var("COMPUTERNAME").or_else(|_| std::env::var("HOSTNAME")).unwrap_or_else(|_| "Q2-Tether".into())
}
