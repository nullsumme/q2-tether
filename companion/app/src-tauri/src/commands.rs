//! The Tauri commands the UI calls. ui/src/lib/api.ts wraps them; keep the two in step.

use std::collections::HashSet;
use std::path::Path;
use std::sync::atomic::AtomicBool;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, State};
use tether_core::device::{self, Found, Hello, PairedDevice, Status};
use tether_core::firmware::{self, FirmwareEvent, FirmwareFile, InstallReport};
use tether_core::library::{Album, Artist, Folder, Item, Playlist, ScanProgress, ScanReport, Track, TrackFilter};
use tether_core::player::{OutputDevice, Playable, PlayerState, QueueView, Repeat};
use tether_core::podcasts::{Episode, Housekeeping, Rules, Show};
use tether_core::sync::{
    self, Context, ItemKind, LogEntry, Plan, PlanOptions, SyncEvent, SyncOptions, SyncReport, UsbCard, UsbTarget,
    WifiTarget,
};
use tether_core::update::Channel;
use tether_core::{Error, Result};

use crate::state::{AppState, FirmwareProgress, Settings, SyncProgress, computer_name, run_wifi_sync};
use crate::update::{UpdateState, Updater};
use crate::watch::FolderWatch;

type S<'a> = State<'a, AppState>;

#[derive(Serialize)]
pub struct AppInfo {
    version: &'static str,
    data_dir: String,
    computer_name: String,
    /// The channel and build number this build came from (no channel: a local build).
    build: tether_core::update::Build,
    /// Why this copy can't update itself (a debug build, not an installed app), if it can't.
    update_blocked: Option<String>,
}

#[tauri::command(rename_all = "snake_case")]
pub fn app_info(st: S<'_>, up: State<'_, Updater>) -> AppInfo {
    AppInfo {
        version: env!("CARGO_PKG_VERSION"),
        data_dir: st.data_dir.display().to_string(),
        computer_name: computer_name(),
        build: up.build.clone(),
        update_blocked: up.target.as_ref().err().cloned(),
    }
}

// ---------------------------------------------------------------------------------------------------------------
// Q2-Tether's own updates (update.rs)

#[tauri::command(rename_all = "snake_case")]
pub fn update_state(up: State<'_, Updater>) -> UpdateState {
    up.state()
}

/// Check for Updates (the sheet's button, and a change of channel).
#[tauri::command(rename_all = "snake_case")]
pub async fn update_check(app: AppHandle, up: State<'_, Updater>, channel: Channel) -> Result<UpdateState> {
    Ok(up.check(&app, channel).await)
}

/// Install: download the offered build of the other channel (or, for a local build, any).
#[tauri::command(rename_all = "snake_case")]
pub async fn update_install(app: AppHandle, up: State<'_, Updater>) -> Result<UpdateState> {
    Ok(up.install(&app).await)
}

/// Restart to Update.
#[tauri::command(rename_all = "snake_case")]
pub fn update_restart(app: AppHandle, up: State<'_, Updater>) -> Result<()> {
    up.restart(&app)
}

#[tauri::command(rename_all = "snake_case")]
pub fn settings_get(st: S<'_>) -> Result<Settings> {
    st.settings()
}

#[tauri::command(rename_all = "snake_case")]
pub fn settings_set(st: S<'_>, settings: Settings) -> Result<()> {
    st.db.set_setting("settings", &settings)
}

// ---------------------------------------------------------------------------------------------------------------
// Library

/// A track's state on the active Q2.
#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum DeviceState {
    /// On the Q2 and wanted.
    On,
    /// Wanted, goes over at the next sync.
    Adding,
    /// On the Q2, leaves at the next sync.
    Removing,
    Off,
}

fn device_state(wanted: bool, on: bool) -> DeviceState {
    match (wanted, on) {
        (true, true) => DeviceState::On,
        (true, false) => DeviceState::Adding,
        (false, true) => DeviceState::Removing,
        (false, false) => DeviceState::Off,
    }
}

#[derive(Serialize)]
pub struct AlbumView {
    #[serde(flatten)]
    album: Album,
    /// Its tracks on the active Q2 now.
    on_q2: usize,
}

#[derive(Serialize)]
pub struct TrackView {
    #[serde(flatten)]
    track: Track,
    device: DeviceState,
}

#[derive(Serialize)]
pub struct AlbumDetail {
    album: AlbumView,
    tracks: Vec<TrackView>,
}

fn on_q2(st: &AppState, kind: ItemKind) -> Result<HashSet<i64>> {
    let Some(dev) = st.active_device()? else { return Ok(HashSet::new()) };
    Ok(sync::state::on_device(&st.db, &dev)?.into_iter().filter(|(k, _)| *k == kind).map(|(_, id)| id).collect())
}

fn track_views(st: &AppState, tracks: Vec<Track>) -> Result<Vec<TrackView>> {
    let on = on_q2(st, ItemKind::Track)?;
    Ok(tracks.into_iter().map(|t| TrackView { device: device_state(t.wanted, on.contains(&t.id)), track: t }).collect())
}

fn album_views(st: &AppState, albums: Vec<Album>) -> Result<Vec<AlbumView>> {
    let on = on_q2(st, ItemKind::Track)?;
    let mut counts = std::collections::HashMap::<i64, usize>::new();
    if !on.is_empty() {
        for t in st.lib.tracks(&TrackFilter::default())? {
            if on.contains(&t.id) {
                *counts.entry(t.album_id).or_default() += 1;
            }
        }
    }
    Ok(albums.into_iter().map(|a| AlbumView { on_q2: counts.get(&a.id).copied().unwrap_or(0), album: a }).collect())
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_folders(st: S<'_>) -> Result<Vec<Folder>> {
    st.lib.folders()
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_add_folder(app: AppHandle, st: S<'_>, watch: State<'_, FolderWatch>, path: String) -> Result<Folder> {
    // Folders inside the new one merge into it: stop watching those.
    let before = st.lib.folders()?;
    let f = st.lib.add_folder(&path)?;
    let after = st.lib.folders()?;
    for old in before.iter().filter(|o| !after.iter().any(|a| a.id == o.id)) {
        watch.remove(old.id);
    }
    watch.add(f.id, &f.path);
    let _ = app.asset_protocol_scope().allow_directory(&f.path, true);
    Ok(f)
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_remove_folder(st: S<'_>, watch: State<'_, FolderWatch>, id: i64) -> Result<()> {
    st.lib.remove_folder(id)?;
    watch.remove(id);
    st.changed();
    Ok(())
}

/// Scans one folder or all; emits `library:scan` (ScanProgress) as it goes.
#[tauri::command(rename_all = "snake_case")]
pub async fn library_scan(app: AppHandle, st: S<'_>, folder_id: Option<i64>) -> Result<ScanReport> {
    let (lib, lock) = (st.lib.clone(), st.scan_lock.clone());
    tauri::async_runtime::spawn_blocking(move || {
        let _scanning = lock.lock().unwrap_or_else(|e| e.into_inner());
        let mut progress = |p: &ScanProgress| {
            let _ = app.emit("library:scan", p);
        };
        match folder_id {
            Some(id) => lib.scan_folder(id, &mut progress),
            None => lib.scan(&mut progress),
        }
    })
    .await
    .map_err(|e| Error::Invalid(e.to_string()))?
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_albums(st: S<'_>) -> Result<Vec<AlbumView>> {
    album_views(&st, st.lib.albums()?)
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_album(st: S<'_>, id: i64) -> Result<AlbumDetail> {
    let album = album_views(&st, vec![st.lib.album(id)?])?.pop().unwrap();
    let tracks = track_views(&st, st.lib.tracks(&TrackFilter { album_id: Some(id), ..Default::default() })?)?;
    Ok(AlbumDetail { album, tracks })
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_artists(st: S<'_>) -> Result<Vec<Artist>> {
    st.lib.artists()
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_artist_albums(st: S<'_>, artist_id: i64) -> Result<Vec<AlbumView>> {
    album_views(&st, st.lib.artist_albums(artist_id)?)
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_tracks(st: S<'_>, filter: Option<TrackFilter>) -> Result<Vec<TrackView>> {
    track_views(&st, st.lib.tracks(&filter.unwrap_or_default())?)
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_playlists(st: S<'_>) -> Result<Vec<Playlist>> {
    st.lib.playlists()
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_playlist_create(st: S<'_>, name: String, track_ids: Vec<i64>) -> Result<i64> {
    st.lib.create_playlist(&name, &track_ids)
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_playlist_set_tracks(st: S<'_>, id: i64, track_ids: Vec<i64>) -> Result<()> {
    st.lib.set_playlist_tracks(id, &track_ids)?;
    st.changed();
    Ok(())
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_playlist_rename(st: S<'_>, id: i64, name: String) -> Result<()> {
    st.lib.rename_playlist(id, &name)?;
    st.changed();
    Ok(())
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_playlist_delete(st: S<'_>, id: i64) -> Result<()> {
    st.lib.delete_playlist(id)?;
    st.changed();
    Ok(())
}

#[derive(Serialize)]
pub struct M3uImport {
    playlist_id: i64,
    /// Entries not found in the library.
    missing: Vec<String>,
}

#[tauri::command(rename_all = "snake_case")]
pub fn library_import_m3u(st: S<'_>, path: String) -> Result<M3uImport> {
    let (playlist_id, missing) = st.lib.import_m3u(&path)?;
    Ok(M3uImport { playlist_id, missing })
}

/// Switches an album, playlist or track on or off for the Q2; it goes on or leaves right away.
#[tauri::command(rename_all = "snake_case")]
pub fn library_set_on_device(st: S<'_>, item: Item, on: bool) -> Result<()> {
    st.lib.set_on_device(item, on)?;
    st.changed();
    Ok(())
}

// ---------------------------------------------------------------------------------------------------------------
// Podcasts

#[derive(Serialize)]
pub struct EpisodeView {
    #[serde(flatten)]
    episode: Episode,
    device: DeviceState,
}

#[tauri::command(rename_all = "snake_case")]
pub fn podcasts_shows(st: S<'_>) -> Result<Vec<Show>> {
    st.pods.shows()
}

#[tauri::command(rename_all = "snake_case")]
pub async fn podcasts_subscribe(st: S<'_>, url: String, rules: Option<Rules>) -> Result<Show> {
    let show = st.pods.subscribe(&url, rules).await?;
    st.changed();
    Ok(show)
}

#[tauri::command(rename_all = "snake_case")]
pub fn podcasts_unsubscribe(st: S<'_>, show_id: i64) -> Result<()> {
    st.pods.unsubscribe(show_id)?;
    st.changed();
    Ok(())
}

#[tauri::command(rename_all = "snake_case")]
pub fn podcasts_episodes(st: S<'_>, show_id: i64) -> Result<Vec<EpisodeView>> {
    let on = on_q2(&st, ItemKind::Episode)?;
    let wanted: HashSet<i64> = st.pods.wanted_on_device(&on)?.into_iter().map(|w| w.episode.id).collect();
    Ok(st
        .pods
        .episodes(show_id)?
        .into_iter()
        .map(|e| EpisodeView { device: device_state(wanted.contains(&e.id), on.contains(&e.id)), episode: e })
        .collect())
}

#[tauri::command(rename_all = "snake_case")]
pub fn podcasts_set_rules(st: S<'_>, show_id: i64, rules: Rules) -> Result<()> {
    st.pods.set_rules(show_id, &rules)?;
    st.changed();
    Ok(())
}

#[tauri::command(rename_all = "snake_case")]
pub fn podcasts_set_played(st: S<'_>, episode_id: i64, played: bool) -> Result<()> {
    st.pods.set_played(episode_id, played)?;
    st.changed();
    Ok(())
}

#[derive(Serialize, Default)]
pub struct PodcastRefresh {
    new_episodes: usize,
    failed: Vec<(i64, String)>,
    housekeeping: Housekeeping,
}

pub async fn refresh_podcasts(st: &AppState) -> Result<PodcastRefresh> {
    let mut out = PodcastRefresh::default();
    let mut new = vec![];
    for (show, r) in st.pods.refresh_all().await? {
        match r {
            Ok(ids) => new.extend(ids),
            Err(e) => out.failed.push((show, e.to_string())),
        }
    }
    out.new_episodes = new.len();
    let on = on_q2(st, ItemKind::Episode)?;
    let wanted: HashSet<i64> = st.pods.wanted_on_device(&on)?.into_iter().map(|w| w.episode.id).collect();
    out.housekeeping = st.pods.housekeeping(&new, &on, &wanted).await?;
    Ok(out)
}

/// Refreshes every feed, downloads new episodes and cleans up per the rules.
#[tauri::command(rename_all = "snake_case")]
pub async fn podcasts_refresh(st: S<'_>) -> Result<PodcastRefresh> {
    let r = refresh_podcasts(&st).await?;
    st.changed();
    Ok(r)
}

// ---------------------------------------------------------------------------------------------------------------
// Devices

#[derive(Serialize)]
pub struct DeviceView {
    device_id: String,
    name: String,
    host: String,
    paired_at: i64,
    /// Answered on the last look.
    online: bool,
    /// Live when online, else the last one seen.
    status: Option<Status>,
    seen_at: Option<i64>,
    synced_at: Option<i64>,
    active: bool,
    syncing: bool,
}

fn device_view(st: &AppState, d: PairedDevice) -> Result<DeviceView> {
    let r = sync::state::remembered(&st.db, &d.device_id)?;
    let live = st.online.lock().unwrap().get(&d.device_id).cloned();
    Ok(DeviceView {
        online: live.is_some(),
        status: live.or(r.status),
        seen_at: r.seen_at,
        synced_at: r.synced_at,
        active: st.active_device()?.as_deref() == Some(d.device_id.as_str()),
        syncing: st.syncs.lock().unwrap().contains_key(&d.device_id),
        device_id: d.device_id,
        name: d.name,
        host: d.host,
        paired_at: d.paired_at,
    })
}

#[tauri::command(rename_all = "snake_case")]
pub fn devices_list(st: S<'_>) -> Result<Vec<DeviceView>> {
    st.store.devices().into_iter().map(|d| device_view(&st, d)).collect()
}

/// Broadcasts for Q2s on the network.
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_discover(timeout_ms: Option<u64>) -> Result<Vec<Found>> {
    Ok(device::discover(Duration::from_millis(timeout_ms.unwrap_or(1500))).await?)
}

/// `hello` at a typed host (`host` or `host:port`).
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_hello(host: String) -> Result<Hello> {
    Ok(device::hello(&host).await?)
}

#[derive(Serialize)]
pub struct PairingStarted {
    host: String,
    device_id: String,
    name: String,
    expires_in: u64,
    client_name: String,
}

/// Asks the Q2 at `host` to show a pairing code.
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_pair_start(st: S<'_>, host: String) -> Result<PairingStarted> {
    let client_name = computer_name();
    let p = device::pair_start(&st.store, &host, &client_name).await?;
    let out = PairingStarted {
        host: p.host.clone(),
        device_id: p.hello.device_id.clone(),
        name: p.hello.name.clone(),
        expires_in: p.expires_in,
        client_name,
    };
    *st.pairing.lock().unwrap() = Some(p);
    Ok(out)
}

/// Sends the code shown on the Q2.
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_pair_finish(st: S<'_>, code: String) -> Result<DeviceView> {
    let pending = st.pairing.lock().unwrap().clone().ok_or_else(|| Error::Invalid("no pairing in progress".into()))?;
    let dev = device::pair_finish(&st.store, &pending, &code).await?;
    *st.pairing.lock().unwrap() = None;
    let _ = st.reach(&dev.device_id).await;
    st.changed();
    device_view(&st, dev)
}

/// Looks for a paired Q2 now (its last address, then discovery).
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_status(st: S<'_>, device_id: String) -> Result<DeviceView> {
    if st.reach(&device_id).await.is_err() {
        st.online.lock().unwrap().remove(&device_id);
    }
    let d = st.store.get(&device_id).ok_or_else(|| Error::NotFound(format!("device {device_id}")))?;
    device_view(&st, d)
}

#[tauri::command(rename_all = "snake_case")]
pub fn devices_set_active(st: S<'_>, device_id: String) -> Result<()> {
    let mut s = st.settings()?;
    s.active_device = Some(device_id);
    st.db.set_setting("settings", &s)
}

/// Names a paired Q2 on this computer (two Q2s both called "Shanling Q2" can't be told apart otherwise).
#[tauri::command(rename_all = "snake_case")]
pub fn devices_rename(st: S<'_>, device_id: String, name: String) -> Result<DeviceView> {
    let name = name.trim();
    if name.is_empty() || name.chars().count() > 40 {
        return Err(Error::Invalid("a name has 1 to 40 characters".into()));
    }
    st.store.modify(&device_id, |d| d.name = name.to_string())?;
    let d = st.store.get(&device_id).ok_or_else(|| Error::NotFound(format!("device {device_id}")))?;
    device_view(&st, d)
}

/// Unpairs (on the Q2 too, when it can be reached).
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_forget(st: S<'_>, device_id: String) -> Result<()> {
    let client = st.client(&device_id)?;
    if client.forget().await.is_err() {
        st.store.remove(&device_id)?;
    }
    st.online.lock().unwrap().remove(&device_id);
    Ok(())
}

/// "From Pocket": the journal events taken from a device, newest first.
#[tauri::command(rename_all = "snake_case")]
pub fn devices_journal(st: S<'_>, device_id: String, limit: Option<i64>) -> Result<Vec<LogEntry>> {
    sync::journal::log(&st.db, &device_id, limit.unwrap_or(100))
}

/// Mounted cards that carry a Tether manifest.
#[tauri::command(rename_all = "snake_case")]
pub fn devices_usb_cards() -> Vec<UsbCard> {
    sync::find_usb_cards()
}

/// Which Q2 a plan or sync is for: a paired one over Wi-Fi, or a card mounted over USB.
#[derive(Clone, Debug, Deserialize)]
#[serde(tag = "via", rename_all = "snake_case")]
pub enum TargetRef {
    Wifi { device_id: String },
    Usb { root: String },
}

/// The next sync's plan (takes the journal first, so it reflects what happened on the Q2).
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_plan(st: S<'_>, target: TargetRef, options: Option<PlanOptions>) -> Result<Plan> {
    let no_events = |_: SyncEvent| {};
    let cancel = AtomicBool::new(false);
    let cx = Context {
        lib: &st.lib,
        pods: &st.pods,
        scratch: &st.scratch,
        events: &no_events,
        cancel: &cancel,
        changes: &st.changes,
    };
    let opts = options.unwrap_or_default();
    match target {
        TargetRef::Wifi { device_id } => {
            let (client, _) = st.reach(&device_id).await?;
            sync::prepare(&mut WifiTarget::new(client), &cx, opts).await
        }
        TargetRef::Usb { root } => sync::prepare(&mut UsbTarget::open(root)?, &cx, opts).await,
    }
}

/// Syncs now (a Resume, or USB); emits `sync:progress` ({device_id, event}) and answers with the report. Without
/// `options`, removes are carried out. A paused Q2's automatic syncs go on again.
#[tauri::command(rename_all = "snake_case")]
pub async fn devices_sync(
    app: AppHandle,
    st: S<'_>,
    target: TargetRef,
    options: Option<SyncOptions>,
) -> Result<SyncReport> {
    let opts = options.unwrap_or_default();
    match target {
        TargetRef::Wifi { device_id } => {
            st.held.lock().unwrap().remove(&device_id);
            run_wifi_sync(&app, &device_id, opts).await
        }
        TargetRef::Usb { root } => {
            let mut usb = UsbTarget::open(root)?;
            let device_id = sync::Target::device_id(&usb).to_string();
            let Some(cancel) = st.begin_sync(&device_id) else {
                return Err(Error::Invalid("a sync or firmware install of this Q2 is already running".into()));
            };
            let id = device_id.clone();
            let events = move |event: SyncEvent| {
                let _ = app.emit("sync:progress", SyncProgress { device_id: id.clone(), event });
            };
            let cx = Context {
                lib: &st.lib,
                pods: &st.pods,
                scratch: &st.scratch,
                events: &events,
                cancel: &cancel,
                changes: &st.changes,
            };
            let r = sync::sync(&mut usb, &cx, opts).await;
            st.end_sync(&device_id);
            r
        }
    }
}

/// Stops a running sync after the current chunk; what was done is committed. No automatic sync of this Q2 until
/// the user resumes it or changes what goes on it.
#[tauri::command(rename_all = "snake_case")]
pub fn devices_sync_cancel(st: S<'_>, device_id: String) -> bool {
    st.held.lock().unwrap().insert(device_id.clone());
    st.cancel_sync(&device_id)
}

// ---------------------------------------------------------------------------------------------------------------
// Firmware

/// Checks an `update.tar` (members, model, MD5s, version) without touching a Q2.
#[tauri::command(rename_all = "snake_case")]
pub async fn firmware_check(path: String) -> Result<FirmwareFile> {
    tauri::async_runtime::spawn_blocking(move || firmware::check(Path::new(&path)))
        .await
        .map_err(|e| Error::Invalid(e.to_string()))?
        .map_err(Error::from)
}

/// Installs the `update.tar` at `path` on a paired Q2 over Wi-Fi: check, upload, the Q2's confirmation, the flash,
/// the Q2 back. Emits `firmware:progress`; answers when the Q2 is back (or declined, or a stock firmware flashes).
#[tauri::command(rename_all = "snake_case")]
pub async fn firmware_install(app: AppHandle, st: S<'_>, device_id: String, path: String) -> Result<InstallReport> {
    let Some(cancel) = st.begin_firmware(&device_id) else {
        return Err(Error::Invalid("a sync or firmware install of this Q2 is already running".into()));
    };
    let result = async {
        let (client, _) = st.reach(&device_id).await?;
        let emitter = app.clone();
        let id = device_id.clone();
        let events = move |event: FirmwareEvent| {
            let _ = emitter.emit("firmware:progress", FirmwareProgress { device_id: id.clone(), event });
        };
        let report =
            firmware::install(client, Path::new(&path), &firmware::InstallOptions::default(), &events, &cancel).await?;
        events(FirmwareEvent::Done { report: report.clone() });
        Ok::<_, Error>(report)
    }
    .await;
    st.end_firmware(&device_id);
    if matches!(&result, Ok(r) if r.hello.is_some()) {
        let _ = st.reach(&device_id).await;
    }
    result
}

/// Stops an install's upload or its waiting (the Q2 then still asks, or still flashes); false when none runs.
#[tauri::command(rename_all = "snake_case")]
pub fn firmware_install_cancel(st: S<'_>, device_id: String) -> bool {
    st.cancel_firmware(&device_id)
}

/// Checks the `update.tar` at `path` and copies it to the root of the card mounted at `root`; emits
/// `firmware:progress` (`copying`) with the card's device id. The user then ejects the card and picks System
/// Update → TF card update on the Q2.
#[tauri::command(rename_all = "snake_case")]
pub async fn firmware_copy_to_card(app: AppHandle, st: S<'_>, root: String, path: String) -> Result<FirmwareFile> {
    let device_id = UsbTarget::open(&root).map(|t| sync::Target::device_id(&t).to_string()).unwrap_or(root.clone());
    let Some(cancel) = st.begin_firmware(&device_id) else {
        return Err(Error::Invalid("a sync or firmware install of this Q2 is already running".into()));
    };
    let id = device_id.clone();
    let size = std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
    let result = tauri::async_runtime::spawn_blocking(move || {
        let mut progress = |done: u64| {
            let _ = app.emit(
                "firmware:progress",
                FirmwareProgress { device_id: id.clone(), event: FirmwareEvent::Copying { done, size } },
            );
        };
        firmware::copy_to_card(Path::new(&root), Path::new(&path), &mut progress, &cancel)
    })
    .await
    .map_err(|e| Error::Invalid(e.to_string()));
    st.end_firmware(&device_id);
    Ok(result??)
}

// ---------------------------------------------------------------------------------------------------------------
// Player

#[tauri::command(rename_all = "snake_case")]
pub fn player_state(st: S<'_>) -> PlayerState {
    st.player.state()
}

/// Plays an album in track order from its `start`th track (default: the first, or a random one when shuffling).
#[tauri::command(rename_all = "snake_case")]
pub fn player_play_album(st: S<'_>, album_id: i64, start: Option<usize>) -> Result<()> {
    st.player.play_album(album_id, start)
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_play_playlist(st: S<'_>, playlist_id: i64, start: Option<usize>) -> Result<()> {
    st.player.play_playlist(playlist_id, start)
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_play_tracks(st: S<'_>, track_ids: Vec<i64>, start: Option<usize>) -> Result<()> {
    if track_ids.is_empty() {
        return Err(Error::Invalid("nothing to play".into()));
    }
    st.player.play_tracks(&track_ids, start)
}

/// Plays an episode from where it was left: its download, else streamed.
#[tauri::command(rename_all = "snake_case")]
pub fn player_play_episode(st: S<'_>, episode_id: i64) -> Result<()> {
    st.pods.episode(episode_id)?;
    st.player.play(vec![Playable::Episode(episode_id)], None)
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_toggle(st: S<'_>) -> Result<()> {
    st.player.toggle()
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_pause(st: S<'_>) -> Result<()> {
    st.player.pause()
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_resume(st: S<'_>) -> Result<()> {
    st.player.resume()
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_stop(st: S<'_>) -> Result<()> {
    st.player.stop()
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_next(st: S<'_>) -> Result<()> {
    st.player.next()
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_previous(st: S<'_>) -> Result<()> {
    st.player.previous()
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_seek(st: S<'_>, seconds: f64) -> Result<()> {
    st.player.seek(seconds)
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_set_volume(st: S<'_>, level: f32) -> Result<()> {
    st.player.set_volume(level)
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_set_shuffle(st: S<'_>, on: bool) -> Result<()> {
    st.player.set_shuffle(on)
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_set_repeat(st: S<'_>, mode: Repeat) -> Result<()> {
    st.player.set_repeat(mode)
}

/// Plays the queue entry at `index` (in the order `player_queue` lists).
#[tauri::command(rename_all = "snake_case")]
pub fn player_jump(st: S<'_>, index: usize) -> Result<()> {
    st.player.jump(index)
}

#[tauri::command(rename_all = "snake_case")]
pub fn player_queue(st: S<'_>) -> Result<QueueView> {
    st.player.queue()
}

#[tauri::command(rename_all = "snake_case")]
pub async fn player_devices(st: S<'_>) -> Result<Vec<OutputDevice>> {
    st.player.devices()
}

/// `device_id` from `player_devices`; `null` follows the system default.
#[tauri::command(rename_all = "snake_case")]
pub fn player_set_device(st: S<'_>, device_id: Option<String>) -> Result<()> {
    st.player.set_device(device_id)
}
