//! Q2-Tether's own update downloads (core/src/update.rs) from a local server.

use std::sync::atomic::AtomicBool;

use sha2::{Digest, Sha256};
use tether_core::update::{self, Build, Channel, Offer};

const BODY: &[u8] = b"a whole new Q2-Tether, many bytes long";

async fn serve() -> std::net::SocketAddr {
    use axum::Router;
    use axum::routing::get;
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let manifest = serde_json::json!({
        "channel": "dev", "version": "0.2.0 dev 9", "build": "9", "tether": "1",
        "platforms": {"macos": {"url": "https://example.com/Q2-Tether-dev-macos.zip", "size": "38",
                                "sha256": hex::encode(Sha256::digest(BODY))}},
    })
    .to_string();
    let app = Router::new()
        .route("/app-dev.json", get(move || async move { manifest.clone() }))
        .route("/Q2-Tether-dev-macos.zip", get(|| async { BODY }));
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    addr
}

fn offer(addr: std::net::SocketAddr, sha256: String) -> Offer {
    Offer {
        channel: Channel::Dev,
        version: "0.2.0 dev 9".into(),
        build: 9,
        url: format!("http://{addr}/Q2-Tether-dev-macos.zip"),
        sha256,
        size: BODY.len() as u64,
        automatic: true,
    }
}

#[tokio::test]
async fn manifest_then_checked_download() {
    let addr = serve().await;
    let http = reqwest::Client::new();
    let json = update::fetch(&http, &format!("http://{addr}/"), Channel::Dev).await.unwrap();
    let me = Build::new("0.2.0", Some("dev"), Some("8"));
    let found = update::offer(&json, Channel::Dev, &me, "macos").unwrap().unwrap();
    assert!(found.automatic);

    let dir = tempfile::tempdir().unwrap();
    std::fs::write(dir.path().join("Q2-Tether-dev-3.zip"), b"an older download").unwrap();
    let seen = std::sync::Mutex::new(Vec::new());
    let o = offer(addr, found.sha256.clone());
    let path =
        update::download(&http, &o, dir.path(), |g, t| seen.lock().unwrap().push((g, t)), &AtomicBool::new(false))
            .await
            .unwrap();
    assert_eq!(std::fs::read(&path).unwrap(), BODY);
    assert_eq!(seen.lock().unwrap().last(), Some(&(38, 38)));
    // The older download is gone; asking again keeps the checked copy.
    assert_eq!(std::fs::read_dir(dir.path()).unwrap().count(), 1);
    let again = update::download(&http, &o, dir.path(), |_, _| {}, &AtomicBool::new(false)).await.unwrap();
    assert_eq!(again, path);
}

#[tokio::test]
async fn a_download_that_isnt_the_build_is_dropped() {
    let addr = serve().await;
    let http = reqwest::Client::new();
    let dir = tempfile::tempdir().unwrap();
    let wrong = offer(addr, "0".repeat(64));
    let e = update::download(&http, &wrong, dir.path(), |_, _| {}, &AtomicBool::new(false)).await.unwrap_err();
    assert!(e.to_string().contains("SHA-256"), "{e}");
    assert_eq!(std::fs::read_dir(dir.path()).unwrap().count(), 0);

    let right = offer(addr, hex::encode(Sha256::digest(BODY)));
    let e = update::download(&http, &right, dir.path(), |_, _| {}, &AtomicBool::new(true)).await.unwrap_err();
    assert!(matches!(e, tether_core::Error::Cancelled));
    assert_eq!(std::fs::read_dir(dir.path()).unwrap().count(), 0);
}

#[cfg(target_os = "macos")]
fn fake_app(dir: &std::path::Path, id: &str, binary: &str) -> std::path::PathBuf {
    let app = dir.join("Q2-Tether.app");
    std::fs::create_dir_all(app.join("Contents/MacOS")).unwrap();
    let plist = format!(
        r#"<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>CFBundleIdentifier</key><string>{id}</string></dict></plist>"#
    );
    std::fs::write(app.join("Contents/Info.plist"), plist).unwrap();
    std::fs::write(app.join("Contents/MacOS/tether-companion"), binary).unwrap();
    app
}

#[cfg(target_os = "macos")]
fn zip_of(app: &std::path::Path, zip: &std::path::Path) {
    let ok = std::process::Command::new("ditto").args(["-c", "-k", "--keepParent"]).arg(app).arg(zip).status().unwrap();
    assert!(ok.success());
}

#[cfg(target_os = "macos")]
#[test]
fn a_mac_update_swaps_the_bundle() {
    let t = tempfile::tempdir().unwrap();
    let (installed, built) = (t.path().join("Applications"), t.path().join("built"));
    let target = fake_app(&installed, "net.nullsumme.tether-companion", "old");
    let new = fake_app(&built, "net.nullsumme.tether-companion", "new");
    let zip = t.path().join("Q2-Tether-dev-9.zip");
    zip_of(&new, &zip);
    update::apply(&zip, &target).unwrap();
    assert_eq!(std::fs::read_to_string(target.join("Contents/MacOS/tether-companion")).unwrap(), "new");
    // Nothing left beside it.
    assert_eq!(std::fs::read_dir(&installed).unwrap().count(), 1);

    // Another app in the zip is refused, and the installed one stays.
    let other = fake_app(&t.path().join("other"), "com.example.other", "evil");
    let bad = t.path().join("bad.zip");
    zip_of(&other, &bad);
    assert!(update::apply(&bad, &target).unwrap_err().to_string().contains("isn't Q2-Tether"));
    assert_eq!(std::fs::read_to_string(target.join("Contents/MacOS/tether-companion")).unwrap(), "new");
    assert_eq!(std::fs::read_dir(&installed).unwrap().count(), 1);
}

#[cfg(windows)]
#[test]
fn a_windows_update_swaps_the_exe() {
    let t = tempfile::tempdir().unwrap();
    let target = t.path().join("Q2-Tether-0.1.0-windows-x64.exe");
    std::fs::write(&target, "old").unwrap();
    let new = t.path().join("Q2-Tether-dev-9.exe");
    std::fs::write(&new, "new").unwrap();
    update::apply(&new, &target).unwrap();
    assert_eq!(std::fs::read_to_string(&target).unwrap(), "new");
    assert_eq!(std::fs::read_to_string(t.path().join("Q2-Tether-0.1.0-windows-x64.exe.old")).unwrap(), "old");
}
