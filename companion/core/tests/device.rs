//! The device client against the fake Q2, end to end.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use fake_q2::{FakeQ2, Options};
use serde_json::json;
use tether_core::device::*;
use tether_core::sha256_file;

struct Rig {
    _dir: tempfile::TempDir,
    card: std::path::PathBuf,
    q2: FakeQ2,
    store: Arc<DeviceStore>,
    client: DeviceClient,
}

async fn paired() -> Rig {
    let dir = tempfile::tempdir().unwrap();
    let card = dir.path().join("card");
    std::fs::create_dir_all(&card).unwrap();
    let q2 = FakeQ2::start(Options::for_tests(&card)).await.unwrap();
    let store = Arc::new(DeviceStore::open(dir.path().join("devices.json")).unwrap());
    let pending = pair_start(&store, &q2.addr().to_string(), "Test Mac").await.unwrap();
    let code = q2.pairing_code().unwrap();
    let dev = pair_finish(&store, &pending, &code).await.unwrap();
    let client = DeviceClient::new(store.clone(), &dev.device_id).unwrap();
    Rig { _dir: dir, card, q2, store, client }
}

fn write_file(dir: &std::path::Path, name: &str, len: usize) -> std::path::PathBuf {
    let p = dir.join(name);
    let bytes: Vec<u8> = (0..len).map(|i| (i * 31 % 251) as u8).collect();
    std::fs::write(&p, bytes).unwrap();
    p
}

#[tokio::test]
async fn discovery_answers() {
    let dir = tempfile::tempdir().unwrap();
    let mut opts = Options::for_tests(dir.path());
    opts.discovery = Some("127.0.0.1:0".parse().unwrap());
    let q2 = FakeQ2::start(opts).await.unwrap();
    let found = discover_at(&[q2.discovery_addr().unwrap()], Duration::from_millis(300)).await.unwrap();
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].device_id, q2.device_id());
    assert_eq!(found[0].name, "Pocket");
    assert_eq!(found[0].host, q2.addr().to_string());
}

#[tokio::test]
async fn pairing_and_signed_calls() {
    let dir = tempfile::tempdir().unwrap();
    let q2 = FakeQ2::start(Options::for_tests(dir.path().join("card"))).await.unwrap();
    let store = DeviceStore::open(dir.path().join("devices.json")).unwrap();
    let host = q2.addr().to_string();
    assert!(!hello(&host).await.unwrap().paired);

    let pending = pair_start(&store, &host, "Test Mac").await.unwrap();
    assert_eq!(pending.expires_in, 120);
    let right = q2.pairing_code().unwrap();
    let wrong = if right == "000000" { "111111" } else { "000000" };
    let err = pair_finish(&store, &pending, wrong).await.unwrap_err();
    assert_eq!(err.code(), Some(&ErrorCode::BadCode));
    // The code as the Q2 shows it, with a space, works too.
    let dev = pair_finish(&store, &pending, &format!("{} {}", &right[..3], &right[3..])).await.unwrap();
    assert_eq!(dev.name, "Pocket");
    assert_eq!(q2.client_names(), vec!["Test Mac"]);

    let store = Arc::new(store);
    let client = DeviceClient::new(store.clone(), &dev.device_id).unwrap();
    assert!(client.hello().await.unwrap().paired);
    let st = client.status().await.unwrap();
    assert!(st.card.present && st.charging);
    assert_eq!(store.get(&dev.device_id).unwrap().seq, 2);
}

#[tokio::test]
async fn pairing_locks_after_five_wrong_codes() {
    let dir = tempfile::tempdir().unwrap();
    let q2 = FakeQ2::start(Options::for_tests(dir.path().join("card"))).await.unwrap();
    let store = DeviceStore::open(dir.path().join("devices.json")).unwrap();
    let pending = pair_start(&store, &q2.addr().to_string(), "Test Mac").await.unwrap();
    let right = q2.pairing_code().unwrap();
    let wrong = if right == "000000" { "111111" } else { "000000" };
    for _ in 0..4 {
        assert_eq!(pair_finish(&store, &pending, wrong).await.unwrap_err().code(), Some(&ErrorCode::BadCode));
    }
    assert_eq!(pair_finish(&store, &pending, wrong).await.unwrap_err().code(), Some(&ErrorCode::PairingLocked));
    assert_eq!(pair_finish(&store, &pending, &right).await.unwrap_err().code(), Some(&ErrorCode::PairingLocked));
}

#[tokio::test]
async fn upload_in_chunks() {
    let r = paired().await;
    let local = write_file(r.card.parent().unwrap(), "a.flac", 2 * CHUNK as usize + 12345);
    let sha = sha256_file(&local).unwrap();
    let size = std::fs::metadata(&local).unwrap().len();
    let req = UploadRequest {
        local: &local,
        path: "Music/Kaito Sora/Bright Lanterns/01 Lantern.flac",
        size,
        sha256: &sha,
        kind: Kind::Music,
        progress: None,
    };
    let mut seen = vec![];
    let done = r.client.upload(&req, &mut |n| seen.push(n), None).await.unwrap();
    assert_eq!(done.path, req.path);
    assert_eq!(seen, vec![0, CHUNK, 2 * CHUNK, size]);
    assert_eq!(sha256_file(&r.card.join(req.path)).unwrap(), sha);
    let m = r.client.manifest(None).await.unwrap().unwrap();
    assert_eq!(m.generation, done.generation);
    assert_eq!(m.files.len(), 1);
    assert_eq!(m.files[0].kind, Kind::Music);
    assert!(r.client.manifest(Some(m.generation)).await.unwrap().is_none());
}

#[tokio::test]
async fn interrupted_upload_resumes() {
    let r = paired().await;
    let local = write_file(r.card.parent().unwrap(), "b.m4a", CHUNK as usize + 1000);
    let sha = sha256_file(&local).unwrap();
    let size = std::fs::metadata(&local).unwrap().len();
    let req = UploadRequest {
        local: &local,
        path: "Music/A/B/01 B.m4a",
        size,
        sha256: &sha,
        kind: Kind::Music,
        progress: None,
    };
    r.q2.interrupt_next_upload_after(3_000_000);
    let mut seen = vec![];
    r.client.upload(&req, &mut |n| seen.push(n), None).await.unwrap();
    // Announced at 0, the connection broke, announced again at what the Q2 kept, then the rest.
    assert_eq!(seen[..2], [0, 3_000_000]);
    assert_eq!(*seen.last().unwrap(), size);
    assert_eq!(sha256_file(&r.card.join(req.path)).unwrap(), sha);
}

#[tokio::test]
async fn complete_part_is_finished_with_an_empty_put() {
    let r = paired().await;
    let local = write_file(r.card.parent().unwrap(), "g.flac", 5000);
    let sha = sha256_file(&local).unwrap();
    let req = UploadRequest {
        local: &local,
        path: "Music/A/G/01 G.flac",
        size: 5000,
        sha256: &sha,
        kind: Kind::Music,
        progress: Some((3, 12)),
    };
    // All bytes arrive, then the link drops before the answer: the part is whole but not placed.
    r.q2.interrupt_next_upload_after(u64::MAX);
    let mut seen = vec![];
    r.client.upload(&req, &mut |n| seen.push(n), None).await.unwrap();
    assert_eq!(seen, vec![0, 5000, 5000]);
    assert_eq!(sha256_file(&r.card.join(req.path)).unwrap(), sha);
    assert_eq!(r.q2.sync_progress(), (Some(3), Some(12)));
}

#[tokio::test]
async fn cancelled_upload_resumes_later() {
    let r = paired().await;
    let local = write_file(r.card.parent().unwrap(), "c.flac", 2 * CHUNK as usize + 5);
    let sha = sha256_file(&local).unwrap();
    let size = std::fs::metadata(&local).unwrap().len();
    let req = UploadRequest {
        local: &local,
        path: "Music/A/C/01 C.flac",
        size,
        sha256: &sha,
        kind: Kind::Music,
        progress: None,
    };
    let cancel = AtomicBool::new(false);
    let err = r
        .client
        .upload(
            &req,
            &mut |n| {
                if n >= CHUNK {
                    cancel.store(true, Ordering::Relaxed)
                }
            },
            Some(&cancel),
        )
        .await
        .unwrap_err();
    assert!(matches!(err, DeviceError::Cancelled));

    // A new client (the app restarted) picks up from the part.
    let client = DeviceClient::new(r.store.clone(), r.client.device_id()).unwrap();
    let mut seen = vec![];
    client.upload(&req, &mut |n| seen.push(n), None).await.unwrap();
    assert_eq!(seen, vec![CHUNK, 2 * CHUNK, size]);
}

#[tokio::test]
async fn hash_mismatch_is_refused() {
    let r = paired().await;
    let local = write_file(r.card.parent().unwrap(), "d.mp3", 1000);
    let size = std::fs::metadata(&local).unwrap().len();
    let wrong = "0".repeat(64);
    let req = UploadRequest {
        local: &local,
        path: "Podcasts/Show/001 E.mp3",
        size,
        sha256: &wrong,
        kind: Kind::Podcast,
        progress: None,
    };
    let err = r.client.upload(&req, &mut |_| {}, None).await.unwrap_err();
    assert_eq!(err.code(), Some(&ErrorCode::HashMismatch));
    assert!(!r.card.join(req.path).exists());
    assert!(r.client.manifest(None).await.unwrap().unwrap().files.is_empty());
}

#[tokio::test]
async fn unmanaged_files_are_left_alone() {
    let r = paired().await;
    std::fs::create_dir_all(r.card.join("Music/Mine")).unwrap();
    std::fs::write(r.card.join("Music/Mine/x.flac"), b"by hand").unwrap();
    let err = r.client.delete_file("Music/Mine/x.flac").await.unwrap_err();
    assert_eq!(err.code(), Some(&ErrorCode::NotManaged));
    assert!(matches!(err, DeviceError::Remote { status: 403, .. }));
    assert_eq!(r.client.delete_file("Music/Mine/y.flac").await.unwrap_err().code(), Some(&ErrorCode::NotFound));

    let local = write_file(r.card.parent().unwrap(), "e.flac", 10);
    let sha = sha256_file(&local).unwrap();
    let req = UploadRequest {
        local: &local,
        path: "Music/Mine/x.flac",
        size: 10,
        sha256: &sha,
        kind: Kind::Music,
        progress: None,
    };
    assert_eq!(r.client.upload(&req, &mut |_| {}, None).await.unwrap_err().code(), Some(&ErrorCode::Conflict));
    let bad = UploadRequest { path: "Music/A:B/x.flac", ..req.clone() };
    assert_eq!(r.client.upload(&bad, &mut |_| {}, None).await.unwrap_err().code(), Some(&ErrorCode::BadPath));
}

#[tokio::test]
async fn delete_and_commit() {
    let r = paired().await;
    let local = write_file(r.card.parent().unwrap(), "f.flac", 100);
    let sha = sha256_file(&local).unwrap();
    let path = "Music/Artist/Album/01 F.flac";
    let req = UploadRequest { local: &local, path, size: 100, sha256: &sha, kind: Kind::Music, progress: None };
    let up = r.client.upload(&req, &mut |_| {}, None).await.unwrap();
    let generation = r.client.delete_file(path).await.unwrap();
    assert_eq!(generation, up.generation + 1);
    assert!(!r.card.join("Music/Artist").exists(), "empty folders go");
    assert!(r.card.join("Music").exists());

    r.q2.set_library_busy(Some(Duration::from_millis(500)));
    assert!(r.client.commit(&[], &[path.to_string()]).await.unwrap(), "applied once the scan is over");
    assert_eq!(r.q2.commits(), vec![json!({"added": [], "removed": [path]})]);

    r.q2.set_library_held(true);
    assert!(!r.client.commit(&[path.to_string()], &[]).await.unwrap(), "held: the Q2 applies it later");
}

#[test]
fn addresses_as_typed() {
    use tether_core::device::normalize_host;
    assert_eq!(normalize_host("192.168.1.42"), "192.168.1.42:7474");
    assert_eq!(normalize_host("127.0.0.1:"), "127.0.0.1:7474");
    assert_eq!(normalize_host(" http://pocket.local:8080/ "), "pocket.local:8080");
    assert_eq!(normalize_host("::1"), "[::1]:7474");
}

#[tokio::test]
async fn journal_and_ack() {
    let r = paired().await;
    r.q2.push_event(json!({"type": "played", "path": "Podcasts/S/040 E.mp3"}));
    r.q2.push_event(json!({"type": "position", "path": "Podcasts/S/041 F.mp3", "seconds": 2172}));
    r.q2.push_event(json!({"type": "favourite", "path": "Music/A/B/01 C.m4a", "on": true}));
    r.q2.push_event(json!({"type": "remove_request", "path": "Music/A/B/"}));
    r.q2.push_event(json!({"type": "something_new", "path": "x"}));
    r.q2.push_event(json!({"type": "plays", "path": "Music/A/B/02 D.m4a", "count": 3}));
    let page = r.client.journal(0).await.unwrap();
    assert_eq!(page.last, 6);
    assert_eq!(page.events.len(), 6);
    assert_eq!(page.events[1].what, Event::Position { path: "Podcasts/S/041 F.mp3".into(), seconds: 2172.0 });
    assert_eq!(page.events[4].what, Event::Unknown);
    assert_eq!(r.client.journal(4).await.unwrap().events.len(), 2);
    r.client.journal_ack(4).await.unwrap();
    assert_eq!(r.q2.unacked_events().len(), 2);
    let mirror = std::fs::read_to_string(r.card.join(".tether/journal.jsonl")).unwrap();
    assert_eq!(mirror.lines().count(), 2);
}

#[tokio::test]
async fn lost_seq_resyncs() {
    let r = paired().await;
    for _ in 0..3 {
        r.client.status().await.unwrap();
    }
    // As if the app crashed and came back with an older devices.json.
    r.store.modify(r.client.device_id(), |d| d.seq = 1).unwrap();
    r.client.status().await.unwrap();
    assert_eq!(r.store.get(r.client.device_id()).unwrap().seq, 4);
}

#[tokio::test]
async fn forget_unpairs_both_sides() {
    let r = paired().await;
    r.client.forget().await.unwrap();
    assert!(r.q2.client_names().is_empty());
    assert!(r.store.devices().is_empty());
}
