//! Q2-Tether updating itself from its update channels, as the Q2's Software Update does (README's Updates):
//! `UPDATE_BASE` app-stable.json and app-dev.json (.github/workflows/channels.yml, dev/channel-manifest.py) name each
//! channel's newest build and, per computer, its file's URL, size and SHA-256.
//!
//! A newer build of the channel this build came from is offered as automatic (downloaded and installed without
//! asking); any build of the other channel (a switch) or any build at all for a local build is offered too, but only
//! installed when the user asks. A download is checked against the manifest's size and hash before it is kept, and
//! [`apply`] swaps it in for the installed app: the `.app` bundle on a Mac, the portable `.exe` on Windows.

use std::collections::HashMap;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

use futures_util::StreamExt;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::{Error, Result};

pub const UPDATE_BASE: &str = "https://github.com/nullsumme/q2-tether/releases/download/updates/";
/// No build of the app is near this; a manifest that says so is wrong.
const SIZE_MAX: u64 = 1 << 30;

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "lowercase")]
pub enum Channel {
    Stable,
    Dev,
}

impl Channel {
    pub fn name(self) -> &'static str {
        match self {
            Channel::Stable => "stable",
            Channel::Dev => "dev",
        }
    }
}

/// What the running app is: the workflows set TETHER_CHANNEL (stable, dev) and TETHER_BUILD (main's commit count)
/// when they build it; a local build has no channel.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Build {
    pub version: String,
    pub channel: Option<Channel>,
    pub build: u64,
}

impl Build {
    pub fn new(version: &str, channel: Option<&str>, build: Option<&str>) -> Build {
        let channel = match channel {
            Some("stable") => Some(Channel::Stable),
            Some("dev") => Some(Channel::Dev),
            _ => None,
        };
        let build = build.and_then(|b| b.parse().ok()).unwrap_or(0);
        Build { version: version.to_string(), channel, build }
    }
}

/// This computer's key in a manifest's `platforms`: the files the workflows build.
pub fn platform() -> Option<&'static str> {
    if cfg!(target_os = "macos") {
        Some("macos")
    } else if cfg!(all(windows, target_arch = "x86_64")) {
        Some("windows-x64")
    } else {
        None
    }
}

/// A build on offer.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Offer {
    pub channel: Channel,
    /// "0.2.0" or "0.2.0 dev 3801".
    pub version: String,
    pub build: u64,
    pub url: String,
    pub sha256: String,
    pub size: u64,
    /// A newer build of the running build's own channel: installed without asking. Otherwise (a switch of channel,
    /// or a local build) only when the user asks.
    pub automatic: bool,
}

/// Every value is a string, as in the firmware's manifests.
#[derive(Deserialize)]
struct Manifest {
    version: String,
    build: String,
    #[serde(default)]
    platforms: HashMap<String, File>,
}

#[derive(Deserialize)]
struct File {
    url: String,
    sha256: String,
    size: String,
}

/// What a channel's manifest offers `me` on `platform`: `None` when `me` is that channel's newest build already.
pub fn offer(json: &[u8], channel: Channel, me: &Build, platform: &str) -> Result<Option<Offer>> {
    let bad = |why: &str| Error::Invalid(format!("the {} channel's manifest {why}", channel.name()));
    let m: Manifest = serde_json::from_slice(json).map_err(|e| bad(&format!("isn't readable: {e}")))?;
    let build: u64 = m.build.parse().map_err(|_| bad("has no build number"))?;
    let Some(f) = m.platforms.get(platform) else {
        return Err(Error::Invalid(format!("the {} channel has no Q2-Tether for this computer", channel.name())));
    };
    let size: u64 = f.size.parse().map_err(|_| bad("has no size"))?;
    if m.version.is_empty() || !f.url.starts_with("https://") || !hex64(&f.sha256) || size == 0 || size > SIZE_MAX {
        return Err(bad("isn't whole"));
    }
    let same = me.channel == Some(channel);
    if same && build <= me.build {
        return Ok(None);
    }
    Ok(Some(Offer {
        channel,
        version: m.version,
        build,
        url: f.url.clone(),
        sha256: f.sha256.clone(),
        size,
        automatic: same,
    }))
}

fn hex64(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// The channel's manifest from `base` (`UPDATE_BASE`, or a test server's).
pub async fn fetch(http: &reqwest::Client, base: &str, channel: Channel) -> Result<Vec<u8>> {
    let url = format!("{base}app-{}.json", channel.name());
    let res = http.get(&url).send().await?.error_for_status()?;
    Ok(res.bytes().await?.to_vec())
}

/// The offer's file in `dir`, downloaded unless a checked copy is there already: its size and SHA-256 must be the
/// manifest's. `progress` gets the bytes so far and the total. Other files in `dir` (older downloads) go.
pub async fn download(
    http: &reqwest::Client,
    offer: &Offer,
    dir: &Path,
    progress: impl Fn(u64, u64),
    cancel: &AtomicBool,
) -> Result<PathBuf> {
    std::fs::create_dir_all(dir)?;
    let ext = if offer.url.ends_with(".zip") { "zip" } else { "exe" };
    let path = dir.join(format!("Q2-Tether-{}-{}.{ext}", offer.channel.name(), offer.build));
    for e in std::fs::read_dir(dir)?.flatten() {
        if e.path() != path {
            let _ = std::fs::remove_file(e.path()).or_else(|_| std::fs::remove_dir_all(e.path()));
        }
    }
    if path.exists() && crate::sha256_file(&path)? == offer.sha256 {
        progress(offer.size, offer.size);
        return Ok(path);
    }
    let part = path.with_extension(format!("{ext}.part"));
    let res = http.get(&offer.url).send().await?.error_for_status()?;
    let mut out = std::fs::File::create(&part)?;
    let mut hash = Sha256::new();
    let mut got = 0u64;
    let mut body = res.bytes_stream();
    while let Some(chunk) = body.next().await {
        if cancel.load(Ordering::Relaxed) {
            drop(out);
            let _ = std::fs::remove_file(&part);
            return Err(Error::Cancelled);
        }
        let chunk = chunk?;
        got += chunk.len() as u64;
        if got > offer.size {
            break;
        }
        hash.update(&chunk);
        out.write_all(&chunk)?;
        progress(got, offer.size);
    }
    out.sync_all()?;
    drop(out);
    if got != offer.size || hex::encode(hash.finalize()) != offer.sha256 {
        let _ = std::fs::remove_file(&part);
        return Err(Error::Invalid("the download isn't the build the channel names (size or SHA-256)".into()));
    }
    std::fs::rename(&part, &path)?;
    Ok(path)
}

/// What gets replaced: the `.app` bundle the running app is in on a Mac, the `.exe` on Windows. An error says why
/// this copy can't update itself (not an installed app, such as a `tauri dev` run; a computer with no builds).
pub fn installed_at() -> Result<PathBuf> {
    let exe = dunce::canonicalize(std::env::current_exe()?)?;
    if cfg!(debug_assertions) {
        return Err(Error::Invalid("a debug build doesn't update itself".into()));
    }
    if cfg!(target_os = "macos") {
        // …/Q2-Tether.app/Contents/MacOS/tether-companion
        let bundle = exe.parent().and_then(Path::parent).and_then(Path::parent);
        match bundle {
            Some(b) if b.extension().is_some_and(|e| e == "app") => Ok(b.to_path_buf()),
            _ => Err(Error::Invalid("only an installed Q2-Tether.app updates itself".into())),
        }
    } else if cfg!(windows) {
        Ok(exe)
    } else {
        Err(Error::Invalid("Q2-Tether doesn't update itself on this computer".into()))
    }
}

#[cfg(any(target_os = "macos", windows))]
fn cant_replace(target: &Path, e: std::io::Error) -> Error {
    let at = target.parent().unwrap_or(target).display();
    Error::Invalid(format!("Q2-Tether can't replace itself in {at} ({e}): download the new build by hand"))
}

/// Swaps the downloaded build (`file`, from [`download`]) in for the installed app at `target` ([`installed_at`]).
/// The running app goes on running from its old files until it quits.
pub fn apply(file: &Path, target: &Path) -> Result<()> {
    #[cfg(target_os = "macos")]
    return apply_mac(file, target);
    #[cfg(windows)]
    return apply_windows(file, target);
    #[cfg(not(any(target_os = "macos", windows)))]
    {
        let _ = (file, target);
        Err(Error::Invalid("Q2-Tether doesn't update itself on this computer".into()))
    }
}

#[cfg(target_os = "macos")]
fn bundle_id(app: &Path) -> Option<String> {
    let out = std::process::Command::new("/usr/bin/plutil")
        .args(["-extract", "CFBundleIdentifier", "raw", "-o", "-"])
        .arg(app.join("Contents/Info.plist"))
        .output()
        .ok()?;
    out.status.success().then(|| String::from_utf8_lossy(&out.stdout).trim().to_string())
}

/// The zip unpacked beside the bundle (same volume, so the swap is two renames), its app checked to be Q2-Tether,
/// then the old bundle moved out and the new one in; the old one is deleted.
#[cfg(target_os = "macos")]
fn apply_mac(zip: &Path, target: &Path) -> Result<()> {
    let parent = target.parent().ok_or_else(|| Error::Invalid("no folder around the app".into()))?;
    let work = parent.join(".Q2-Tether-update");
    let _ = std::fs::remove_dir_all(&work);
    std::fs::create_dir(&work).map_err(|e| cant_replace(target, e))?;
    let result = (|| {
        let ok = std::process::Command::new("/usr/bin/ditto").arg("-x").arg("-k").arg(zip).arg(&work).status()?;
        if !ok.success() {
            return Err(Error::Invalid("the download didn't unpack".into()));
        }
        let new = std::fs::read_dir(&work)?
            .flatten()
            .map(|e| e.path())
            .find(|p| p.extension().is_some_and(|e| e == "app"))
            .ok_or_else(|| Error::Invalid("the download has no Q2-Tether.app".into()))?;
        let id = bundle_id(target);
        if id.is_none() || bundle_id(&new) != id {
            return Err(Error::Invalid("the download isn't Q2-Tether".into()));
        }
        let old = work.join("old.app");
        std::fs::rename(target, &old).map_err(|e| cant_replace(target, e))?;
        if let Err(e) = std::fs::rename(&new, target) {
            let _ = std::fs::rename(&old, target);
            return Err(cant_replace(target, e));
        }
        Ok(())
    })();
    let _ = std::fs::remove_dir_all(&work);
    result
}

/// Windows lets a running .exe be renamed, not overwritten: it becomes `<exe>.old` ([`clean_up`] deletes it at the
/// next start) and the new one is copied in under the same name.
#[cfg(windows)]
fn apply_windows(exe: &Path, target: &Path) -> Result<()> {
    let old = old_exe(target);
    let _ = std::fs::remove_file(&old);
    std::fs::rename(target, &old).map_err(|e| cant_replace(target, e))?;
    if let Err(e) = std::fs::copy(exe, target) {
        let _ = std::fs::remove_file(target);
        let _ = std::fs::rename(&old, target);
        return Err(cant_replace(target, e));
    }
    Ok(())
}

#[cfg(windows)]
fn old_exe(target: &Path) -> PathBuf {
    let mut s = target.as_os_str().to_owned();
    s.push(".old");
    PathBuf::from(s)
}

/// At start: the last update's leftovers (Windows' `<exe>.old`).
pub fn clean_up() {
    #[cfg(windows)]
    if let Ok(target) = installed_at() {
        let _ = std::fs::remove_file(old_exe(&target));
    }
}

/// Starts the app at `target` once this process (pid) has quit, so the two never run at once.
pub fn relaunch(target: &Path) -> Result<()> {
    let pid = std::process::id().to_string();
    #[cfg_attr(not(any(target_os = "macos", windows)), allow(unused_variables, unused_mut))]
    let mut cmd: std::process::Command;
    #[cfg(target_os = "macos")]
    {
        cmd = std::process::Command::new("/bin/sh");
        cmd.args([
            "-c",
            r#"while kill -0 "$1" 2>/dev/null; do sleep 0.2; done; exec /usr/bin/open -n "$2""#,
            "sh",
            &pid,
        ])
        .arg(target);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let exe = target.display().to_string().replace('\'', "''");
        cmd = std::process::Command::new("powershell");
        cmd.args(["-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command"])
            .arg(format!("Wait-Process -Id {pid} -ErrorAction SilentlyContinue; Start-Process -FilePath '{exe}'"))
            .creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    #[cfg(not(any(target_os = "macos", windows)))]
    {
        let _ = (target, pid);
        return Err(Error::Invalid("Q2-Tether doesn't update itself on this computer".into()));
    }
    #[allow(unreachable_code)]
    {
        use std::process::Stdio;
        cmd.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn()?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SHA: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

    fn manifest(build: &str) -> Vec<u8> {
        serde_json::json!({
            "channel": "dev", "version": format!("0.2.0 dev {build}"), "build": build, "tether": "1",
            "files": ["https://example.com/Q2-Tether-dev-macos.zip"],
            "platforms": {"macos": {"url": "https://example.com/Q2-Tether-dev-macos.zip", "sha256": SHA, "size": "1234"}},
        })
        .to_string()
        .into_bytes()
    }

    #[test]
    fn newer_build_of_own_channel_is_automatic() {
        let me = Build::new("0.2.0", Some("dev"), Some("100"));
        let o = offer(&manifest("101"), Channel::Dev, &me, "macos").unwrap().unwrap();
        assert!(o.automatic);
        assert_eq!((o.build, o.size, o.sha256.as_str()), (101, 1234, SHA));
        assert_eq!(offer(&manifest("100"), Channel::Dev, &me, "macos").unwrap(), None);
        assert_eq!(offer(&manifest("99"), Channel::Dev, &me, "macos").unwrap(), None);
    }

    #[test]
    fn switch_or_local_build_is_offered_by_hand() {
        let stable = Build::new("0.2.0", Some("stable"), Some("200"));
        let o = offer(&manifest("150"), Channel::Dev, &stable, "macos").unwrap().unwrap();
        assert!(!o.automatic);
        let local = Build::new("0.2.0", None, None);
        assert_eq!(local.channel, None);
        assert!(!offer(&manifest("1"), Channel::Dev, &local, "macos").unwrap().unwrap().automatic);
    }

    #[test]
    fn bad_manifests_are_refused() {
        let me = Build::new("0.2.0", Some("dev"), Some("1"));
        assert!(
            offer(&manifest("5"), Channel::Dev, &me, "windows-x64").unwrap_err().to_string().contains("no Q2-Tether")
        );
        assert!(offer(b"{\"version\":\"0.1.0\",\"build\":\"3\",\"files\":[]}", Channel::Dev, &me, "macos").is_err());
        let mut m: serde_json::Value = serde_json::from_slice(&manifest("5")).unwrap();
        m["platforms"]["macos"]["sha256"] = "abc".into();
        assert!(offer(m.to_string().as_bytes(), Channel::Dev, &me, "macos").is_err());
        m["platforms"]["macos"]["sha256"] = SHA.into();
        m["platforms"]["macos"]["url"] = "http://example.com/x.zip".into();
        assert!(offer(m.to_string().as_bytes(), Channel::Dev, &me, "macos").is_err());
        assert!(offer(b"not json", Channel::Dev, &me, "macos").is_err());
    }

    #[test]
    fn build_reads_the_workflow_variables() {
        assert_eq!(Build::new("1.0.0", Some("stable"), Some("42")).channel, Some(Channel::Stable));
        assert_eq!(
            Build::new("1.0.0", Some("bogus"), Some("x")),
            Build { version: "1.0.0".into(), channel: None, build: 0 }
        );
    }
}
