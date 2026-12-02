//! Firmware installs: the `update.tar` check, the install over the link against the fake Q2 (OK, Cancel, refusals,
//! the link going away and coming back with the new version) and the copy onto a mounted card.

use std::path::{Path, PathBuf};
use std::sync::atomic::AtomicBool;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use fake_q2::{Answer, FakeQ2, Options};
use md5::{Digest, Md5};
use tether_core::device::*;
use tether_core::firmware::*;
use tether_core::sha256_file;

// ---------------------------------------------------------------------------------------------------------------
// Building update.tar files

/// One ustar header and its data, padded to 512-byte blocks.
fn member(out: &mut Vec<u8>, name: &str, kind: u8, data: &[u8]) {
    let mut h = [0u8; 512];
    h[..name.len()].copy_from_slice(name.as_bytes());
    h[100..108].copy_from_slice(if kind == b'5' { b"0000755\0" } else { b"0000644\0" });
    h[108..116].copy_from_slice(b"0000000\0");
    h[116..124].copy_from_slice(b"0000000\0");
    h[124..136].copy_from_slice(format!("{:011o}\0", data.len()).as_bytes());
    h[136..148].copy_from_slice(format!("{:011o}\0", 1_763_000_000u64).as_bytes());
    h[148..156].copy_from_slice(b"        ");
    h[156] = kind;
    h[257..263].copy_from_slice(b"ustar\0");
    h[263..265].copy_from_slice(b"00");
    let sum: u32 = h.iter().map(|&b| u32::from(b)).sum();
    h[148..156].copy_from_slice(format!("{sum:06o}\0 ").as_bytes());
    out.extend_from_slice(&h);
    out.extend_from_slice(data);
    out.resize(out.len().div_ceil(512) * 512, 0);
}

fn md5(b: &[u8]) -> String {
    hex::encode(Md5::digest(b))
}

fn payload(len: usize, seed: u8) -> Vec<u8> {
    (0..len).map(|i| (i as u8).wrapping_mul(31).wrapping_add(seed)).collect()
}

fn info(model: &str, version: &str, kernel: &[u8], rootfs: &[u8]) -> String {
    format!(
        "{model}\n{version}\n{}  recovery-update/xImage\n{}  recovery-update/rootfs.squashfs\n",
        md5(kernel),
        md5(rootfs)
    )
}

fn write_tar(path: &Path, members: &[(&str, u8, Vec<u8>)]) -> PathBuf {
    let mut out = vec![];
    for (name, kind, data) in members {
        member(&mut out, name, *kind, data);
    }
    out.resize(out.len() + 1024, 0);
    out.resize(out.len().div_ceil(10240) * 10240, 0);
    std::fs::write(path, out).unwrap();
    path.to_path_buf()
}

/// A good update for `version`, named `update-<version>.tar` in `dir`.
fn update_tar(dir: &Path, version: &str) -> PathBuf {
    let (kernel, rootfs) = (payload(70_000, 1), payload(300_001, 2));
    write_tar(
        &dir.join(format!("update-{}.tar", version.replace('.', "_"))),
        &[
            ("firmware_v20.info", b'0', info("Shanling Q2", version, &kernel, &rootfs).into_bytes()),
            ("recovery-update/", b'5', vec![]),
            ("recovery-update/xImage", b'0', kernel),
            ("recovery-update/rootfs.squashfs", b'0', rootfs),
        ],
    )
}

fn bad_file(r: Result<FirmwareFile, FirmwareError>) -> String {
    match r {
        Err(FirmwareError::BadFile(m)) => m,
        other => panic!("expected BadFile, got {other:?}"),
    }
}

#[test]
fn checks_a_good_update() {
    let dir = tempfile::tempdir().unwrap();
    let p = update_tar(dir.path(), "V045i");
    let f = check(&p).unwrap();
    assert_eq!(f.version, "V045i");
    assert_eq!(f.flavor, Flavor::Tether);
    assert_eq!(f.size, std::fs::metadata(&p).unwrap().len());
    assert_eq!(f.sha256, sha256_file(&p).unwrap());

    let stock = check(&update_tar(dir.path(), "V1.36")).unwrap();
    assert_eq!(stock.flavor, Flavor::Stock);
}

#[test]
fn refuses_what_isnt_a_q2_update() {
    let dir = tempfile::tempdir().unwrap();
    let d = dir.path();
    let (k, r) = (payload(5000, 1), payload(9000, 2));
    let good = |model: &str, version: &str| info(model, version, &k, &r).into_bytes();
    let dir_m = ("recovery-update/", b'5', vec![]);
    let kernel = ("recovery-update/xImage", b'0', k.clone());
    let rootfs = ("recovery-update/rootfs.squashfs", b'0', r.clone());

    let m = bad_file(check(&write_tar(
        &d.join("model.tar"),
        &[("firmware_v20.info", b'0', good("Shanling M0", "V045i")), dir_m.clone(), kernel.clone(), rootfs.clone()],
    )));
    assert!(m.contains("Shanling M0"), "{m}");

    let m = bad_file(check(&write_tar(
        &d.join("md5.tar"),
        &[
            ("firmware_v20.info", b'0', good("Shanling Q2", "V045i")),
            dir_m.clone(),
            kernel.clone(),
            ("recovery-update/rootfs.squashfs", b'0', payload(9000, 3)),
        ],
    )));
    assert!(m.contains("rootfs.squashfs") && m.contains("MD5"), "{m}");

    let m = bad_file(check(&write_tar(
        &d.join("extra.tar"),
        &[
            ("firmware_v20.info", b'0', good("Shanling Q2", "V045i")),
            dir_m.clone(),
            kernel.clone(),
            rootfs.clone(),
            ("readme.txt", b'0', b"hi".to_vec()),
        ],
    )));
    assert!(m.contains("readme.txt"), "{m}");

    let m = bad_file(check(&write_tar(
        &d.join("missing.tar"),
        &[("firmware_v20.info", b'0', good("Shanling Q2", "V045i")), dir_m.clone(), kernel.clone()],
    )));
    assert!(m.contains("isn't a Q2 firmware update"), "{m}");

    let m = bad_file(check(&write_tar(
        &d.join("order.tar"),
        &[dir_m.clone(), kernel.clone(), rootfs.clone(), ("firmware_v20.info", b'0', good("Shanling Q2", "V045i"))],
    )));
    assert!(m.contains("first"), "{m}");

    let m = bad_file(check(&write_tar(
        &d.join("version.tar"),
        &[("firmware_v20.info", b'0', good("Shanling Q2", "V45i")), dir_m.clone(), kernel.clone(), rootfs.clone()],
    )));
    assert!(m.contains("five characters"), "{m}");

    std::fs::write(d.join("noise.tar"), payload(4096, 9)).unwrap();
    assert!(bad_file(check(&d.join("noise.tar"))).contains("isn't a tar archive"));

    let full = std::fs::read(update_tar(d, "V045i")).unwrap();
    std::fs::write(d.join("short.tar"), &full[..40_000]).unwrap();
    assert!(bad_file(check(&d.join("short.tar"))).contains("ends early"));

    std::fs::write(d.join("empty.tar"), b"").unwrap();
    assert!(bad_file(check(&d.join("empty.tar"))).contains("empty"));
}

/// The real builds, when this machine has them (Tether's dev build and Shanling's V1.36).
#[test]
#[ignore]
fn checks_real_updates() {
    for (var, flavor) in [("TETHER_UPDATE_TAR", Flavor::Tether), ("STOCK_UPDATE_TAR", Flavor::Stock)] {
        if let Ok(p) = std::env::var(var) {
            let f = check(Path::new(&p)).unwrap();
            assert_eq!(f.flavor, flavor, "{p}: {f:?}");
            println!("{p}: {} {} bytes", f.version, f.size);
        }
    }
}

// ---------------------------------------------------------------------------------------------------------------
// Over the link

struct Rig {
    dir: tempfile::TempDir,
    card: PathBuf,
    q2: FakeQ2,
    client: Arc<DeviceClient>,
}

async fn rig(f: impl FnOnce(&mut Options)) -> Rig {
    let dir = tempfile::tempdir().unwrap();
    let card = dir.path().join("card");
    std::fs::create_dir_all(&card).unwrap();
    let mut opts = Options::for_tests(&card);
    // Windows takes 1-2 s to refuse a connection to a closed localhost port, so a shorter flash goes unseen.
    opts.flash_time = Duration::from_millis(if cfg!(windows) { 3000 } else { 700 });
    f(&mut opts);
    let q2 = FakeQ2::start(opts).await.unwrap();
    let store = Arc::new(DeviceStore::open(dir.path().join("devices.json")).unwrap());
    let pending = pair_start(&store, &q2.addr().to_string(), "Test Mac").await.unwrap();
    let dev = pair_finish(&store, &pending, &q2.pairing_code().unwrap()).await.unwrap();
    let client = Arc::new(DeviceClient::new(store, &dev.device_id).unwrap());
    Rig { dir, card, q2, client }
}

fn quick() -> InstallOptions {
    InstallOptions {
        poll: Duration::from_millis(100),
        confirm_timeout: Duration::from_secs(20),
        back_timeout: Duration::from_secs(20),
        discovery: Discovery::Off,
    }
}

type Events = Arc<Mutex<Vec<FirmwareEvent>>>;

fn recorder() -> (Events, impl Fn(FirmwareEvent) + Send + Sync) {
    let events: Events = Arc::default();
    let e = events.clone();
    (events, move |ev| e.lock().unwrap().push(ev))
}

/// The event types in order, uploads folded into one.
fn stages(events: &Events) -> Vec<&'static str> {
    let mut out: Vec<&'static str> = vec![];
    for e in events.lock().unwrap().iter() {
        let s = match e {
            FirmwareEvent::Checked { .. } => "checked",
            FirmwareEvent::Uploading { .. } => "uploading",
            FirmwareEvent::Confirm => "confirm",
            FirmwareEvent::Installing => "installing",
            FirmwareEvent::Copying { .. } => "copying",
            FirmwareEvent::Done { .. } => "done",
        };
        if out.last() != Some(&s) {
            out.push(s);
        }
    }
    out
}

async fn until(what: &str, f: impl Fn() -> bool) {
    for _ in 0..200 {
        if f() {
            return;
        }
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
    panic!("timed out waiting for {what}");
}

fn nothing_uploaded(r: &Rig) {
    assert!(!r.card.join("update.tar").exists());
    let parts = std::fs::read_dir(r.card.join(".tether/incoming")).unwrap().count();
    assert_eq!(parts, 0);
}

#[tokio::test]
async fn ok_on_the_q2_flashes_and_it_comes_back_with_the_new_version() {
    let r = rig(|_| {}).await;
    assert_eq!(r.client.hello().await.unwrap().version.as_deref(), Some("V044i"));
    let tar = update_tar(r.dir.path(), "V045i");
    let size = std::fs::metadata(&tar).unwrap().len();
    let (events, on) = recorder();
    let cancel = AtomicBool::new(false);
    let opts = quick();
    let saw_flash = AtomicBool::new(false);
    let (report, ()) = tokio::join!(install(r.client.clone(), &tar, &opts, &on, &cancel), async {
        until("the confirmation", || r.q2.install_state() == "asked").await;
        let fw = r.client.firmware().await.unwrap();
        assert_eq!(fw.install, InstallState::Asked);
        assert_eq!(fw.card.unwrap().version.as_deref(), Some("V045i"));
        assert!(r.q2.answer_firmware(Answer::Ok));
        until("the flash", || r.q2.flashing()).await;
        saw_flash.store(true, std::sync::atomic::Ordering::Relaxed);
    });
    let report = report.unwrap();
    assert!(saw_flash.into_inner());
    assert_eq!(report.outcome, Outcome::Updated);
    assert_eq!(report.version.as_deref(), Some("V045i"));
    let hello = report.hello.unwrap();
    assert!(hello.paired, "the Q2 still knows this desktop after the flash");
    assert_eq!(hello.version.as_deref(), Some("V045i"));
    assert_eq!(r.q2.version(), "V045i");
    assert_eq!(stages(&events), ["checked", "uploading", "confirm", "installing"]);
    let ev = events.lock().unwrap();
    assert_eq!(
        ev[0],
        FirmwareEvent::Checked {
            version: "V045i".into(),
            size,
            flavor: Flavor::Tether,
            installed: Some("V044i".into())
        }
    );
    assert!(ev.contains(&FirmwareEvent::Uploading { done: size, size }));
    // The upload never touched the manifest.
    assert!(r.q2.manifest()["files"].as_array().unwrap().is_empty());
}

#[tokio::test]
async fn firmware_auto_flashes_by_itself() {
    let r = rig(|o| o.firmware_auto = Some((Answer::Ok, Duration::from_millis(300)))).await;
    let tar = update_tar(r.dir.path(), "V010t");
    let (_events, on) = recorder();
    let report = install(r.client.clone(), &tar, &quick(), &on, &AtomicBool::new(false)).await.unwrap();
    assert_eq!((report.outcome, report.version.as_deref()), (Outcome::Updated, Some("V010t")));
    // Installing it again is the same version now.
    let err = install(r.client.clone(), &tar, &quick(), &on, &AtomicBool::new(false)).await.unwrap_err();
    assert!(matches!(err, FirmwareError::SameVersion { ref version } if version == "V010t"), "{err}");
}

#[tokio::test]
async fn cancel_on_the_q2_declines() {
    let r = rig(|_| {}).await;
    let tar = update_tar(r.dir.path(), "V045i");
    let (events, on) = recorder();
    let cancel = AtomicBool::new(false);
    let opts = quick();
    let (report, ()) = tokio::join!(install(r.client.clone(), &tar, &opts, &on, &cancel), async {
        until("the confirmation", || r.q2.install_state() == "asked").await;
        // As the standalone fake takes it from a developer.
        let url = format!("http://{}/_fake/firmware", r.q2.addr());
        let res = reqwest::Client::new().post(url).body(r#"{"answer":"cancel"}"#).send().await.unwrap();
        assert_eq!(res.status(), 200);
    });
    let report = report.unwrap();
    assert_eq!(report.outcome, Outcome::Declined);
    assert_eq!(report.version.as_deref(), Some("V044i"));
    assert_eq!(r.q2.version(), "V044i");
    assert_eq!(stages(&events), ["checked", "uploading", "confirm"]);
    assert_eq!(r.client.firmware().await.unwrap().install, InstallState::Declined);
}

#[tokio::test]
async fn the_installed_version_is_refused_before_uploading() {
    let r = rig(|o| o.version = "V045i".into()).await;
    let tar = update_tar(r.dir.path(), "V045i");
    let (_e, on) = recorder();
    let err = install(r.client.clone(), &tar, &quick(), &on, &AtomicBool::new(false)).await.unwrap_err();
    assert!(matches!(err, FirmwareError::SameVersion { .. }), "{err}");
    assert_eq!(err.to_string(), "The Q2 already runs V045i.");
    nothing_uploaded(&r);
}

#[tokio::test]
async fn a_bad_tar_is_refused_before_uploading() {
    let r = rig(|_| {}).await;
    let p = r.dir.path().join("update.tar");
    std::fs::write(&p, payload(100_000, 4)).unwrap();
    let (events, on) = recorder();
    let err = install(r.client.clone(), &p, &quick(), &on, &AtomicBool::new(false)).await.unwrap_err();
    assert!(matches!(err, FirmwareError::BadFile(_)), "{err}");
    assert!(events.lock().unwrap().is_empty());
    nothing_uploaded(&r);
}

#[tokio::test]
async fn a_low_battery_is_refused() {
    let r = rig(|_| {}).await;
    r.q2.set_battery(9, false);
    let tar = update_tar(r.dir.path(), "V045i");
    let (_e, on) = recorder();
    let err = install(r.client.clone(), &tar, &quick(), &on, &AtomicBool::new(false)).await.unwrap_err();
    assert!(matches!(err, FirmwareError::BatteryLow { .. }), "{err}");
    assert!(err.to_string().contains("9%"), "{err}");
    nothing_uploaded(&r);

    // On the charger it's fine; the Q2's own refusal when it runs low after the upload.
    let f = check(&tar).unwrap();
    let req = UploadRequest {
        local: &f.path,
        path: "update.tar",
        size: f.size,
        sha256: &f.sha256,
        kind: Kind::Firmware,
        progress: None,
    };
    let up = r.client.upload(&req, &mut |_| {}, None).await.unwrap();
    assert_eq!(up.path, "update.tar");
    assert_eq!(std::fs::read(r.card.join("update.tar")).unwrap(), std::fs::read(&tar).unwrap());
    let err = r.client.firmware_install(&f.sha256).await.unwrap_err();
    assert_eq!(err.code(), Some(&ErrorCode::BatteryLow));
    r.q2.set_battery(9, true);
    assert_eq!(r.client.firmware_install(&f.sha256).await.unwrap(), InstallState::Asked);
    // Another hash than the card's is not_found.
    let err = r.client.firmware_install(&"0".repeat(64)).await.unwrap_err();
    assert_eq!(err.code(), Some(&ErrorCode::NotFound));
}

#[tokio::test]
async fn firmware_takes_only_update_tar() {
    let r = rig(|_| {}).await;
    let tar = update_tar(r.dir.path(), "V045i");
    let f = check(&tar).unwrap();
    let mut req = UploadRequest {
        local: &f.path,
        path: "Music/A/B/update.tar",
        size: f.size,
        sha256: &f.sha256,
        kind: Kind::Firmware,
        progress: None,
    };
    let err = r.client.upload_start(&req).await.unwrap_err();
    assert_eq!(err.code(), Some(&ErrorCode::BadPath));
    req.path = "update.tar";
    req.kind = Kind::Music;
    let err = r.client.upload_start(&req).await.unwrap_err();
    assert_eq!(err.code(), Some(&ErrorCode::BadPath));
}

#[tokio::test]
async fn an_older_q2_cant_install_from_here() {
    let r = rig(|o| o.firmware = false).await;
    let hello = r.client.hello().await.unwrap();
    assert!(hello.version.is_none() && !hello.has("firmware"));
    let tar = update_tar(r.dir.path(), "V045i");
    let (_e, on) = recorder();
    let err = install(r.client.clone(), &tar, &quick(), &on, &AtomicBool::new(false)).await.unwrap_err();
    assert!(matches!(err, FirmwareError::Unsupported { .. }), "{err}");
    nothing_uploaded(&r);
}

#[tokio::test]
async fn stock_firmware_ends_when_the_link_goes() {
    let r = rig(|o| o.firmware_auto = Some((Answer::Ok, Duration::from_millis(200)))).await;
    let tar = update_tar(r.dir.path(), "V1.36");
    let (events, on) = recorder();
    let report = install(r.client.clone(), &tar, &quick(), &on, &AtomicBool::new(false)).await.unwrap();
    assert_eq!(report.outcome, Outcome::NoLink);
    assert_eq!(stages(&events), ["checked", "uploading", "confirm", "installing"]);
    if let FirmwareEvent::Checked { flavor, .. } = &events.lock().unwrap()[0] {
        assert_eq!(*flavor, Flavor::Stock);
    }
}

#[tokio::test]
async fn waiting_for_the_ok_can_be_stopped() {
    let r = rig(|_| {}).await;
    let tar = update_tar(r.dir.path(), "V045i");
    let (_e, on) = recorder();
    let cancel = AtomicBool::new(false);
    let opts = quick();
    let (res, ()) = tokio::join!(install(r.client.clone(), &tar, &opts, &on, &cancel), async {
        until("the confirmation", || r.q2.install_state() == "asked").await;
        cancel.store(true, std::sync::atomic::Ordering::Relaxed);
    });
    assert!(matches!(res, Err(FirmwareError::Cancelled)));
}

// ---------------------------------------------------------------------------------------------------------------
// Over USB

#[test]
fn copies_to_a_mounted_card() {
    let dir = tempfile::tempdir().unwrap();
    let card = dir.path().join("card");
    std::fs::create_dir_all(&card).unwrap();
    std::fs::write(card.join("update.tar"), b"an old one").unwrap();
    let tar = update_tar(dir.path(), "V045i");
    let mut last = 0;
    let f = copy_to_card(&card, &tar, &mut |d| last = d, &AtomicBool::new(false)).unwrap();
    assert_eq!(f.version, "V045i");
    assert_eq!(last, f.size);
    assert_eq!(std::fs::read(card.join("update.tar")).unwrap(), std::fs::read(&tar).unwrap());
    let names: Vec<_> = std::fs::read_dir(&card).unwrap().map(|e| e.unwrap().file_name()).collect();
    assert_eq!(names, ["update.tar"]);

    let bad = dir.path().join("bad.tar");
    std::fs::write(&bad, payload(2000, 5)).unwrap();
    assert!(matches!(copy_to_card(&card, &bad, &mut |_| {}, &AtomicBool::new(false)), Err(FirmwareError::BadFile(_))));
    assert_eq!(std::fs::read(card.join("update.tar")).unwrap(), std::fs::read(&tar).unwrap());
}
