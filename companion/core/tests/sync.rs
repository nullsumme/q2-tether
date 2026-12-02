//! Sync end to end: planner and executor against the fake Q2 over Wi-Fi, and against a card folder over USB.

mod common;

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use common::{T, wav};
use fake_q2::{FakeQ2, Options};
use serde_json::json;
use tether_core::db::Db;
use tether_core::device::*;
use tether_core::library::{Item, Library, TrackFilter};
use tether_core::podcasts::Podcasts;
use tether_core::sync::*;

struct App {
    dir: tempfile::TempDir,
    lib: Library,
    pods: Podcasts,
    events: Arc<Mutex<Vec<SyncEvent>>>,
    cancel: AtomicBool,
    changes: AtomicU64,
}

impl App {
    fn new() -> App {
        let dir = tempfile::tempdir().unwrap();
        let db = Arc::new(Db::open(dir.path().join("app/db.sqlite")).unwrap());
        let lib = Library::new(db.clone(), dir.path().join("app/art"));
        let pods = Podcasts::new(db, dir.path().join("app/podcasts"));
        App { dir, lib, pods, events: Arc::default(), cancel: AtomicBool::new(false), changes: AtomicU64::new(0) }
    }

    fn music(&self) -> PathBuf {
        self.dir.path().join("Music")
    }

    fn scratch(&self) -> PathBuf {
        self.dir.path().join("app/scratch")
    }

    fn album(&self, title: &str) -> i64 {
        self.lib.albums().unwrap().into_iter().find(|a| a.title == title).unwrap().id
    }
}

macro_rules! cx {
    ($app:expr, $scratch:expr) => {{
        let events = $app.events.clone();
        Context {
            lib: &$app.lib,
            pods: &$app.pods,
            scratch: $scratch,
            events: Box::leak(Box::new(move |e: SyncEvent| events.lock().unwrap().push(e))),
            cancel: &$app.cancel,
            changes: &$app.changes,
        }
    }};
}

/// Album "Bright Lanterns" (3 tracks), album "Paper Satellites" (2 tracks), scanned.
fn library(app: &App) {
    let m = app.music();
    for (i, t) in ["Lantern", "Breakwater", "Harbour"].iter().enumerate() {
        wav(
            &m.join(format!("Kaito Sora/Bright Lanterns/0{i}.wav")),
            &T { title: t, track: i as u32 + 1, art: i == 0, ..T::default() },
            i as u8 + 1,
        );
    }
    for (i, t) in ["Orbit", "Signal"].iter().enumerate() {
        let tags = T { title: t, album: "Paper Satellites", track: i as u32 + 1, ..T::default() };
        wav(&m.join(format!("Kaito Sora/Paper Satellites/0{i}.wav")), &tags, i as u8 + 10);
    }
    app.lib.add_folder(&m).unwrap();
    app.lib.scan(&mut |_| {}).unwrap();
}

async fn pair(app: &App, card: &Path) -> (FakeQ2, Arc<DeviceClient>) {
    let q2 = FakeQ2::start(Options::for_tests(card)).await.unwrap();
    let store = Arc::new(DeviceStore::open(app.dir.path().join("app/devices.json")).unwrap());
    let pending = pair_start(&store, &q2.addr().to_string(), "Test Mac").await.unwrap();
    let dev = pair_finish(&store, &pending, &q2.pairing_code().unwrap()).await.unwrap();
    let client = Arc::new(DeviceClient::new(store, &dev.device_id).unwrap());
    (q2, client)
}

fn paths(adds: &[PlanAdd]) -> Vec<&str> {
    adds.iter().map(|a| a.path.as_str()).collect()
}

#[tokio::test]
async fn wifi_sync_end_to_end() {
    let app = App::new();
    library(&app);
    let card = app.dir.path().join("card");
    let (q2, client) = pair(&app, &card).await;
    let feed = common::serve_podcast("The Long Interview", 7).await;
    app.pods.subscribe(&format!("http://{feed}/feed.xml"), None).await.unwrap();

    let bl = app.album("Bright Lanterns");
    let ps = app.album("Paper Satellites");
    app.lib.set_on_device(Item::Album(bl), true).unwrap();
    let signal = app.lib.tracks(&TrackFilter { album_id: Some(ps), ..Default::default() }).unwrap()[1].id;
    let pl = app.lib.create_playlist("Evening", &[signal]).unwrap();
    app.lib.set_on_device(Item::Playlist(pl), true).unwrap();

    // The plan.
    let scratch = app.scratch();
    let cx = cx!(app, &scratch);
    let mut wifi = WifiTarget::new(client.clone());
    let plan = prepare(&mut wifi, &cx, PlanOptions::default()).await.unwrap();
    assert_eq!(
        paths(&plan.adds),
        [
            "Music/Kaito Sora/Bright Lanterns/01 Lantern.wav",
            "Music/Kaito Sora/Bright Lanterns/02 Breakwater.wav",
            "Music/Kaito Sora/Bright Lanterns/03 Harbour.wav",
            "Music/Kaito Sora/Paper Satellites/02 Signal.wav",
            "Podcasts/The Long Interview/007 Episode 7_ Field Notes.mp3",
            "Podcasts/The Long Interview/006 Episode 6_ Field Notes.mp3",
            "Podcasts/The Long Interview/005 Episode 5_ Field Notes.mp3",
            "Podcasts/The Long Interview/004 Episode 4_ Field Notes.mp3",
            "Podcasts/The Long Interview/003 Episode 3_ Field Notes.mp3",
            "_explaylist_data/Evening.m3u",
        ]
    );
    assert_eq!(plan.adds[0].reason, "Album switched on");
    assert_eq!(plan.adds[3].reason, "In playlist Evening");
    assert_eq!(plan.adds[4].reason, "Latest 5 unplayed");
    assert!(plan.adds[4].needs_download);
    assert!(plan.removes.is_empty() && plan.fits);

    // The sync.
    let report = sync(&mut wifi, &cx, SyncOptions::default()).await.unwrap();
    assert_eq!(report.added.len(), 10, "{:?}", report.failed);
    assert!(report.failed.is_empty() && report.stopped.is_none());
    let m = client.manifest(None).await.unwrap().unwrap();
    assert_eq!(m.files.len(), 10);
    let commits = q2.commits();
    assert_eq!(commits.len(), 1);
    assert_eq!(commits[0]["added"].as_array().unwrap().len(), 10);
    let m3u = std::fs::read_to_string(card.join("_explaylist_data/Evening.m3u")).unwrap();
    assert!(m3u.contains("/mnt/mmc/Music/Kaito Sora/Paper Satellites/02 Signal.wav\n"), "{m3u}");
    let original = app.music().join("Kaito Sora/Bright Lanterns/00.wav");
    assert_eq!(
        std::fs::read(card.join(&plan.adds[0].path)).unwrap(),
        std::fs::read(original).unwrap(),
        "byte for byte"
    );
    {
        let ev = app.events.lock().unwrap();
        assert!(ev.iter().any(|e| matches!(e, SyncEvent::Uploading { .. })));
        assert!(matches!(ev.last(), Some(SyncEvent::Done { .. })));
        let queued = ev.iter().find_map(|e| match e {
            SyncEvent::Planned { add_files, .. } => Some(add_files.iter().map(|a| a.path.clone()).collect::<Vec<_>>()),
            _ => None,
        });
        assert_eq!(queued, Some(report.added.clone()), "the whole queue is known up front, in sending order");
    }

    // Nothing to do the second time.
    let again = prepare(&mut wifi, &cx, PlanOptions::default()).await.unwrap();
    assert!(again.is_empty(), "{:?}", again);
    assert_eq!(again.keep, 10);

    // On the Q2: episode 7 played, a heart, plays, and "remove at the next sync" on Bright Lanterns.
    q2.push_event(json!({"type": "played", "path": "Podcasts/The Long Interview/007 Episode 7_ Field Notes.mp3"}));
    q2.push_event(json!({"type": "favourite", "path": "Music/Kaito Sora/Bright Lanterns/01 Lantern.wav", "on": true}));
    q2.push_event(json!({"type": "plays", "path": "Music/Kaito Sora/Bright Lanterns/01 Lantern.wav", "count": 3}));
    q2.push_event(json!({"type": "remove_request", "path": "Music/Kaito Sora/Bright Lanterns/"}));
    let plan = prepare(&mut wifi, &cx, PlanOptions::default()).await.unwrap();
    assert!(q2.unacked_events().is_empty(), "the journal is acknowledged once imported");
    let lantern = app.lib.tracks(&TrackFilter { album_id: Some(bl), ..Default::default() }).unwrap()[0].clone();
    assert!(lantern.favourite);
    assert_eq!(lantern.play_count, 3);
    assert_eq!(app.lib.album(bl).unwrap().on_device, tether_core::library::OnDevice::Off);
    assert_eq!(paths(&plan.adds), ["Podcasts/The Long Interview/002 Episode 2_ Field Notes.mp3"]);
    let reasons: Vec<(&str, &str)> = plan.removes.iter().map(|r| (r.path.as_str(), r.reason.as_str())).collect();
    assert_eq!(
        reasons,
        [
            ("Music/Kaito Sora/Bright Lanterns/01 Lantern.wav", "Removed on the Q2"),
            ("Music/Kaito Sora/Bright Lanterns/02 Breakwater.wav", "Removed on the Q2"),
            ("Music/Kaito Sora/Bright Lanterns/03 Harbour.wav", "Removed on the Q2"),
            ("Podcasts/The Long Interview/007 Episode 7_ Field Notes.mp3", "Played on the Q2"),
        ]
    );
    let log = journal::log(app.lib.db(), client.device_id(), 10).unwrap();
    assert_eq!(log.len(), 4);
    assert_eq!(log[0].title.as_deref(), Some("Kaito Sora – Bright Lanterns"));

    // Ask before removing: only the add happens.
    let held =
        execute(&mut wifi, &cx, &plan, SyncOptions { apply_removes: false, ..Default::default() }).await.unwrap();
    assert_eq!((held.added.len(), held.removed.len(), held.removes_held), (1, 0, 4));
    let report = sync(&mut wifi, &cx, SyncOptions::default()).await.unwrap();
    assert_eq!(report.removed.len(), 4);
    assert!(!card.join("Music/Kaito Sora/Bright Lanterns").exists());
    assert_eq!(client.manifest(None).await.unwrap().unwrap().files.len(), 7);

    // A file copied by hand sits where an add wants to go: the add takes " (2)" and the file stays.
    std::fs::write(card.join("Music/Kaito Sora/Paper Satellites/01 Orbit.wav"), b"mine").unwrap();
    app.lib.set_on_device(Item::Album(ps), true).unwrap();
    let report = sync(&mut wifi, &cx, SyncOptions::default()).await.unwrap();
    assert_eq!(report.added, ["Music/Kaito Sora/Paper Satellites/01 Orbit (2).wav"]);
    assert_eq!(std::fs::read(card.join("Music/Kaito Sora/Paper Satellites/01 Orbit.wav")).unwrap(), b"mine");
}

/// Switches made while a sync runs join it: it plans again after the file in flight, sends what was switched on and
/// takes back what was switched off, in one sync with one commit.
#[tokio::test]
async fn changes_during_a_sync_join_it() {
    let app = App::new();
    library(&app);
    let card = app.dir.path().join("card");
    let (q2, client) = pair(&app, &card).await;
    let bl = app.album("Bright Lanterns");
    let ps = app.album("Paper Satellites");
    app.lib.set_on_device(Item::Album(bl), true).unwrap();

    // After the first file: Paper Satellites on, Bright Lanterns (whose first song just went over) off.
    let changes = Arc::new(AtomicU64::new(0));
    let events = Arc::new(Mutex::new(Vec::new()));
    let (lib, ch, ev) = (app.lib.clone(), changes.clone(), events.clone());
    let on_event = move |e: SyncEvent| {
        if matches!(e, SyncEvent::Uploaded { .. }) && ch.load(Ordering::Relaxed) == 0 {
            lib.set_on_device(Item::Album(ps), true).unwrap();
            lib.set_on_device(Item::Album(bl), false).unwrap();
            ch.fetch_add(1, Ordering::Relaxed);
        }
        ev.lock().unwrap().push(e);
    };
    let scratch = app.scratch();
    let cx = Context {
        lib: &app.lib,
        pods: &app.pods,
        scratch: &scratch,
        events: &on_event,
        cancel: &app.cancel,
        changes: &changes,
    };
    let report = sync(&mut WifiTarget::new(client.clone()), &cx, SyncOptions::default()).await.unwrap();

    let ps_files =
        ["Music/Kaito Sora/Paper Satellites/01 Orbit.wav", "Music/Kaito Sora/Paper Satellites/02 Signal.wav"];
    assert_eq!(report.added, ps_files, "{report:?}");
    assert!(report.removed.is_empty(), "a file sent and taken back in one sync never reached the library");
    let mut on_card: Vec<_> = client.manifest(None).await.unwrap().unwrap().files.into_iter().map(|f| f.path).collect();
    on_card.sort();
    assert_eq!(on_card, ps_files);
    let commits = q2.commits();
    assert_eq!(commits.len(), 1);
    assert_eq!(commits[0]["added"], json!(ps_files));
    assert_eq!(commits[0]["removed"], json!([]));

    let plans: Vec<_> = events
        .lock()
        .unwrap()
        .iter()
        .filter_map(|e| match e {
            SyncEvent::Planned { add_files, remove_files, .. } => Some((
                add_files.iter().map(|a| a.path.clone()).collect::<Vec<_>>(),
                remove_files.iter().map(|r| r.path.clone()).collect::<Vec<_>>(),
            )),
            _ => None,
        })
        .collect();
    assert_eq!(plans.len(), 2, "{plans:?}");
    assert_eq!(plans[0].0.len(), 3);
    assert_eq!(
        plans[1],
        (ps_files.map(String::from).to_vec(), vec!["Music/Kaito Sora/Bright Lanterns/01 Lantern.wav".to_string()])
    );
}

#[tokio::test]
async fn a_journal_taken_twice_at_once_is_imported_once() {
    // The device page's plan and a background sync both take the journal; their events went in twice.
    let app = App::new();
    library(&app);
    let card = app.dir.path().join("card");
    let (q2, client) = pair(&app, &card).await;
    let scratch = app.scratch();
    let cx = cx!(app, &scratch);
    for _ in 0..5 {
        q2.push_event(json!({"type": "plays", "path": "Music/Kaito Sora/Bright Lanterns/01 Lantern.wav", "count": 1}));
    }
    let (mut a, mut b) = (WifiTarget::new(client.clone()), WifiTarget::new(client.clone()));
    let (x, y) = tokio::join!(take_journal(&mut a, &cx), take_journal(&mut b, &cx));
    assert_eq!(x.unwrap() + y.unwrap(), 5);
    assert_eq!(journal::log(app.lib.db(), client.device_id(), 50).unwrap().len(), 5);
    assert!(q2.unacked_events().is_empty());
}

#[tokio::test]
async fn nothing_to_do_and_a_held_library() {
    let app = App::new();
    library(&app);
    let card = app.dir.path().join("card");
    let (q2, client) = pair(&app, &card).await;
    let scratch = app.scratch();
    let cx = cx!(app, &scratch);
    let mut wifi = WifiTarget::new(client.clone());
    let opts = SyncOptions::default();

    assert!(!sync_needed(&mut wifi, &cx, opts).await.unwrap().sync, "nothing switched on: no sync");
    app.lib.set_on_device(Item::Album(app.album("Paper Satellites")), true).unwrap();
    assert!(sync_needed(&mut wifi, &cx, opts).await.unwrap().sync);

    q2.set_library_held(true);
    let report = sync(&mut wifi, &cx, opts).await.unwrap();
    assert_eq!(report.added.len(), 2);
    assert!(report.library_pending, "the Q2 answered pending");
    assert!(!sync_needed(&mut wifi, &cx, opts).await.unwrap().sync, "a held commit is the Q2's, not sent again");

    q2.set_library_held(false);
    let played = &report.added[0];
    q2.push_event(json!({"type": "played", "path": played}));
    let n = sync_needed(&mut wifi, &cx, opts).await.unwrap();
    assert_eq!((n.sync, n.journal_events), (false, 1), "the journal is taken even when there is nothing to sync");
    app.lib.set_on_device(Item::Album(app.album("Paper Satellites")), false).unwrap();
    assert!(sync_needed(&mut wifi, &cx, opts).await.unwrap().sync, "removes it may carry out");
    let held = SyncOptions { apply_removes: false, ..opts };
    assert!(!sync_needed(&mut wifi, &cx, held).await.unwrap().sync, "removes that wait for the user aren't work");
    let report = sync(&mut wifi, &cx, opts).await.unwrap();
    assert_eq!(report.removed.len(), 2);
    assert!(!report.library_pending);
}

#[tokio::test]
async fn fresh_library_adopts_what_is_on_the_card() {
    let app = App::new();
    library(&app);
    let card = app.dir.path().join("card");
    let (_q2, client) = pair(&app, &card).await;
    app.lib.set_on_device(Item::Album(app.album("Bright Lanterns")), true).unwrap();
    let scratch = app.scratch();
    let cx = cx!(app, &scratch);
    let mut wifi = WifiTarget::new(client.clone());
    assert_eq!(sync(&mut wifi, &cx, SyncOptions::default()).await.unwrap().added.len(), 3);

    // The app's database is lost; the same music is added again.
    let db = Arc::new(Db::open(app.dir.path().join("other.sqlite")).unwrap());
    let lib = Library::new(db.clone(), app.dir.path().join("art2"));
    let pods = Podcasts::new(db, app.dir.path().join("pods2"));
    lib.add_folder(app.music()).unwrap();
    lib.scan(&mut |_| {}).unwrap();
    let id = lib.albums().unwrap().into_iter().find(|a| a.title == "Bright Lanterns").unwrap().id;
    lib.set_on_device(Item::Album(id), true).unwrap();
    let m = client.manifest(None).await.unwrap().unwrap();
    let p = plan(&lib, &pods, &m, None, PlanOptions::default()).unwrap();
    assert!(p.is_empty(), "{p:?}");
    assert_eq!(p.keep, 3);

    // With nothing selected, files it doesn't know stay unless asked.
    lib.set_on_device(Item::Album(id), false).unwrap();
    let db2 = Arc::new(Db::open_in_memory().unwrap());
    let empty = Library::new(db2.clone(), app.dir.path().join("art3"));
    let p = plan(&empty, &Podcasts::new(db2, app.dir.path().join("p3")), &m, None, PlanOptions::default()).unwrap();
    assert!(p.removes.is_empty());
    assert_eq!(p.untracked.len(), 3);
    let p = plan(&lib, &pods, &m, None, PlanOptions { remove_untracked: false }).unwrap();
    assert_eq!(p.removes.len(), 3, "known files that are switched off go");
}

#[tokio::test]
async fn usb_sync() {
    let app = App::new();
    library(&app);
    let card = app.dir.path().join("Q2CARD");
    std::fs::create_dir_all(card.join(".tether")).unwrap();
    std::fs::write(
        card.join(".tether/manifest.json"),
        r#"{"v": 1, "device_id": "q2-usb", "generation": 5, "files": []}"#,
    )
    .unwrap();
    std::fs::write(
        card.join(".tether/journal.jsonl"),
        "{\"seq\": 3, \"at\": 1764330000, \"type\": \"plays\", \"path\": \"Music/x.flac\", \"count\": 1}\n",
    )
    .unwrap();
    app.lib.set_on_device(Item::Album(app.album("Paper Satellites")), true).unwrap();

    let scratch = app.scratch();
    let cx = cx!(app, &scratch);
    let mut usb = UsbTarget::open(&card).unwrap();
    let report = sync(&mut usb, &cx, SyncOptions::default()).await.unwrap();
    assert_eq!(report.via, "usb");
    assert_eq!(report.journal_events, 1);
    assert_eq!(report.added.len(), 2);
    let ack: serde_json::Value =
        serde_json::from_slice(&std::fs::read(card.join(".tether/journal-ack.json")).unwrap()).unwrap();
    assert_eq!(ack, json!({"acked": 3}));
    let m: Manifest = serde_json::from_slice(&std::fs::read(card.join(".tether/manifest.json")).unwrap()).unwrap();
    assert_eq!((m.generation, m.files.len()), (7, 2));
    assert!(card.join("Music/Kaito Sora/Paper Satellites/01 Orbit.wav").exists());
    let leftovers: Vec<_> = walk(&card).into_iter().filter(|p| p.contains("tether-part")).collect();
    assert!(leftovers.is_empty());

    // Deleted from the card by hand (the manifest still lists it): sent again, not counted as there.
    std::fs::remove_dir_all(card.join("Music/Kaito Sora/Paper Satellites")).unwrap();
    let mut usb = UsbTarget::open(&card).unwrap();
    assert_eq!(prepare(&mut usb, &cx, PlanOptions::default()).await.unwrap().adds.len(), 2);
    assert_eq!(sync(&mut usb, &cx, SyncOptions::default()).await.unwrap().added.len(), 2);
    assert!(card.join("Music/Kaito Sora/Paper Satellites/01 Orbit.wav").exists());

    // Switched off before the card was ejected: the pending commit is merged.
    app.lib.set_on_device(Item::Album(app.album("Paper Satellites")), false).unwrap();
    let mut usb = UsbTarget::open(&card).unwrap();
    let report = sync(&mut usb, &cx, SyncOptions::default()).await.unwrap();
    assert_eq!(report.removed.len(), 2);
    let commit: serde_json::Value =
        serde_json::from_slice(&std::fs::read(card.join(".tether/commit.json")).unwrap()).unwrap();
    assert_eq!(commit["added"], json!([]));
    assert_eq!(commit["removed"].as_array().unwrap().len(), 2);
    assert!(!card.join("Music/Kaito Sora").exists());
}

#[test]
fn macos_sidecars_of_what_a_usb_sync_wrote_go() {
    let dir = tempfile::tempdir().unwrap();
    let card = dir.path();
    let album = card.join("Music/A/B");
    std::fs::create_dir_all(&album).unwrap();
    std::fs::create_dir_all(card.join(".tether")).unwrap();
    for f in ["Music/A/B/01 X.m4a", "Music/A/B/._01 X.m4a", "Music/A/._B", "Music/._A", ".tether/._manifest.json"] {
        std::fs::write(card.join(f), b"x").unwrap();
    }
    std::fs::write(album.join("._mine.m4a"), b"someone else's").unwrap();
    tether_core::sync::target::drop_apple_double(card, ["Music/A/B/01 X.m4a"].into_iter());
    let mut left = walk(card);
    left.sort();
    let left: Vec<_> =
        left.iter().map(|p| p.strip_prefix(&*card.to_string_lossy()).unwrap().replace('\\', "/")).collect();
    assert_eq!(left, ["/Music/A/B/._mine.m4a", "/Music/A/B/01 X.m4a"]);
}

fn walk(dir: &Path) -> Vec<String> {
    let mut out = vec![];
    for e in std::fs::read_dir(dir).unwrap().flatten() {
        if e.file_type().unwrap().is_dir() {
            out.extend(walk(&e.path()));
        } else {
            out.push(e.path().to_string_lossy().into_owned());
        }
    }
    out
}
