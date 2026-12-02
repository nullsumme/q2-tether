//! Against a real link helper instead of the fake: the firmware's `q2link` (its host build) or a Q2.
//! Ignored by default. Run with the helper's address and a shell command that prints its pairing code:
//!
//! ```sh
//! TETHER_LINK_HOST=127.0.0.1:27474 TETHER_LINK_CODE_CMD='grep ^code= /tmp/ql/q2link.state' \
//!     cargo test -p tether-core --test interop -- --ignored --nocapture
//! ```

mod common;

use std::sync::Arc;
use std::sync::atomic::AtomicBool;

use common::{T, wav};
use tether_core::db::Db;
use tether_core::device::*;
use tether_core::library::{Item, Library};
use tether_core::podcasts::Podcasts;
use tether_core::sync::*;

fn code(cmd: &str) -> String {
    let out = std::process::Command::new("sh").args(["-c", cmd]).output().unwrap();
    String::from_utf8_lossy(&out.stdout).chars().filter(char::is_ascii_digit).collect()
}

#[tokio::test]
#[ignore]
async fn against_a_real_link() {
    let (Ok(host), Ok(code_cmd)) = (std::env::var("TETHER_LINK_HOST"), std::env::var("TETHER_LINK_CODE_CMD")) else {
        panic!("set TETHER_LINK_HOST and TETHER_LINK_CODE_CMD");
    };
    let dir = tempfile::tempdir().unwrap();
    let store = Arc::new(DeviceStore::open(dir.path().join("devices.json")).unwrap());
    let pending = pair_start(&store, &host, "Interop test").await.unwrap();
    tokio::time::sleep(std::time::Duration::from_millis(500)).await;
    let dev = pair_finish(&store, &pending, &code(&code_cmd)).await.unwrap();
    let client = Arc::new(DeviceClient::new(store.clone(), &dev.device_id).unwrap());
    assert!(client.hello().await.unwrap().paired);
    println!("status: {:?}", client.status().await.unwrap());

    // A whole sync of a small library, then the same again (nothing to do), then everything off.
    let db = Arc::new(Db::open(dir.path().join("db.sqlite")).unwrap());
    let lib = Library::new(db.clone(), dir.path().join("art"));
    let pods = Podcasts::new(db, dir.path().join("pods"));
    let music = dir.path().join("Music");
    for (i, t) in ["Lantern", "Breakwater"].iter().enumerate() {
        wav(&music.join(format!("A/0{i}.wav")), &T { title: t, track: i as u32 + 1, ..T::default() }, i as u8 + 1);
    }
    // One file bigger than a chunk.
    let big = music.join("A/03.wav");
    wav(&big, &T { title: "Long", track: 3, ..T::default() }, 3);
    let mut bytes = std::fs::read(&big).unwrap();
    bytes.extend((0..9_000_000u32).map(|i| (i % 251) as u8));
    std::fs::write(&big, bytes).unwrap();
    lib.add_folder(&music).unwrap();
    lib.scan(&mut |_| {}).unwrap();
    let album = lib.albums().unwrap()[0].id;
    lib.set_on_device(Item::Album(album), true).unwrap();
    let p = lib.create_playlist("Interop", &[lib.tracks(&Default::default()).unwrap()[0].id]).unwrap();
    lib.set_on_device(Item::Playlist(p), true).unwrap();

    let cancel = AtomicBool::new(false);
    let changes = std::sync::atomic::AtomicU64::new(0);
    let events = |e: SyncEvent| println!("{e:?}");
    let scratch = dir.path().join("scratch");
    let cx = Context { lib: &lib, pods: &pods, scratch: &scratch, events: &events, cancel: &cancel, changes: &changes };
    let mut wifi = WifiTarget::new(client.clone());
    let report = sync(&mut wifi, &cx, SyncOptions::default()).await.unwrap();
    assert_eq!(report.added.len(), 4, "{report:?}");
    assert!(report.failed.is_empty());
    let again = prepare(&mut wifi, &cx, PlanOptions::default()).await.unwrap();
    assert!(again.is_empty(), "{again:?}");

    lib.set_on_device(Item::Album(album), false).unwrap();
    lib.set_on_device(Item::Playlist(p), false).unwrap();
    let report = sync(&mut wifi, &cx, SyncOptions::default()).await.unwrap();
    assert_eq!(report.removed.len(), 4, "{report:?}");
    // A Q2's card may hold other managed files (an earlier sync's): only this test's are gone.
    let left = client.manifest(None).await.unwrap().unwrap().files;
    assert!(left.iter().all(|f| !report.removed.contains(&f.path)), "{left:?}");

    match client.journal(0).await {
        Ok(page) => println!("journal: {page:?}"),
        Err(e) if e.code() == Some(&ErrorCode::NotFound) => println!("no journal call on this helper yet"),
        Err(e) => panic!("{e}"),
    }
    client.forget().await.unwrap();
}

/// A firmware install against a real link: `TETHER_FW_TAR` is an `update.tar` of another version than the Q2's.
/// Answer the confirmation on the Q2 (Cancel on the emulator, which can't flash); prints how it ended.
#[tokio::test]
#[ignore]
async fn firmware_against_a_real_link() {
    let (Ok(host), Ok(code_cmd), Ok(tar)) =
        (std::env::var("TETHER_LINK_HOST"), std::env::var("TETHER_LINK_CODE_CMD"), std::env::var("TETHER_FW_TAR"))
    else {
        panic!("set TETHER_LINK_HOST, TETHER_LINK_CODE_CMD and TETHER_FW_TAR");
    };
    use tether_core::firmware::{Discovery, InstallOptions, install};
    let dir = tempfile::tempdir().unwrap();
    let store = Arc::new(DeviceStore::open(dir.path().join("devices.json")).unwrap());
    let pending = pair_start(&store, &host, "Interop test").await.unwrap();
    tokio::time::sleep(std::time::Duration::from_millis(500)).await;
    let dev = pair_finish(&store, &pending, &code(&code_cmd)).await.unwrap();
    let client = Arc::new(DeviceClient::new(store.clone(), &dev.device_id).unwrap());
    let hello = client.hello().await.unwrap();
    println!("hello: {hello:?}");
    assert!(hello.has("firmware"));
    let opts = InstallOptions {
        confirm_timeout: std::time::Duration::from_secs(300),
        back_timeout: std::time::Duration::from_secs(120),
        discovery: Discovery::Off,
        ..Default::default()
    };
    let events = |e| println!("{e:?}");
    let report = install(client.clone(), std::path::Path::new(&tar), &opts, &events, &AtomicBool::new(false)).await;
    println!("report: {report:?}");
    println!("firmware: {:?}", client.firmware().await);
    client.forget().await.unwrap();
    report.unwrap();
}
