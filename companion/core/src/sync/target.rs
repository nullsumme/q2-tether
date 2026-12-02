//! Where a sync writes: a [`Target`] is a Q2 over Wi-Fi ([`WifiTarget`], the link) or a Q2's card mounted as a USB
//! drive ([`UsbTarget`], following protocol.md "USB"). Both refuse the same things with the same codes
//! (`not_managed`, `conflict`, `hash_mismatch`), so the executor treats them alike.

use std::future::Future;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::AtomicBool;

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::device::{DeviceClient, DeviceError, ErrorCode, JournalEvent, Manifest, ManifestFile, UploadRequest};
use crate::error::{Error, Result};

/// A Q2 a sync can run against.
pub trait Target: Send {
    /// The Q2's device id.
    fn device_id(&self) -> &str;
    /// `wifi` or `usb`.
    fn via(&self) -> &'static str;
    /// Journal events after `after`, oldest first.
    fn journal(&mut self, after: u64) -> impl Future<Output = Result<Vec<JournalEvent>>> + Send;
    /// Lets the Q2 forget events up to `upto`.
    fn ack(&mut self, upto: u64) -> impl Future<Output = Result<()>> + Send;
    fn manifest(&mut self) -> impl Future<Output = Result<Manifest>> + Send;
    /// Free bytes on the card, when known.
    fn free_space(&mut self) -> impl Future<Output = Result<Option<u64>>> + Send;
    /// Places a file; `progress` gets the bytes written so far.
    fn upload(
        &mut self,
        req: &UploadRequest<'_>,
        progress: &mut (dyn FnMut(u64) + Send),
        cancel: &AtomicBool,
    ) -> impl Future<Output = Result<()>> + Send;
    /// Deletes a managed file.
    fn delete(&mut self, path: &str) -> impl Future<Output = Result<()>> + Send;
    /// Tells the Q2's Library what changed.
    /// Hands the library changes over; true when they are in the Q2's library now, false when it applies them later.
    fn commit(&mut self, added: &[String], removed: &[String]) -> impl Future<Output = Result<bool>> + Send;
}

/// A refusal with a protocol code, as the link would answer.
fn refused(status: u16, code: ErrorCode, message: impl Into<String>) -> Error {
    Error::Device(DeviceError::Remote {
        status,
        code,
        message: message.into(),
        offset: None,
        seq: None,
        retry_after: None,
    })
}

/// The Q2 over Wi-Fi.
pub struct WifiTarget {
    client: Arc<DeviceClient>,
}

impl WifiTarget {
    pub fn new(client: Arc<DeviceClient>) -> WifiTarget {
        WifiTarget { client }
    }
}

impl Target for WifiTarget {
    fn device_id(&self) -> &str {
        self.client.device_id()
    }

    fn via(&self) -> &'static str {
        "wifi"
    }

    async fn journal(&mut self, after: u64) -> Result<Vec<JournalEvent>> {
        // The Q2 may answer in pages; keep asking until nothing new comes.
        let mut out: Vec<JournalEvent> = vec![];
        let mut from = after;
        loop {
            let page = match self.client.journal(from).await {
                Ok(p) => p,
                // A helper without a journal yet (firmware in development): nothing happened, as far as we know.
                Err(DeviceError::Remote { code: ErrorCode::NotFound, .. }) if out.is_empty() => {
                    tracing::warn!("the Q2 has no journal call; skipping it");
                    return Ok(vec![]);
                }
                Err(e) => return Err(e.into()),
            };
            let Some(last) = page.events.iter().map(|e| e.seq).max().filter(|s| *s > from) else { break };
            out.extend(page.events.into_iter().filter(|e| e.seq > from));
            from = last;
            if from >= page.last {
                break;
            }
        }
        Ok(out)
    }

    async fn ack(&mut self, upto: u64) -> Result<()> {
        Ok(self.client.journal_ack(upto).await?)
    }

    async fn manifest(&mut self) -> Result<Manifest> {
        self.client.manifest(None).await?.ok_or_else(|| Error::Invalid("the Q2 sent no manifest".into()))
    }

    async fn free_space(&mut self) -> Result<Option<u64>> {
        Ok(Some(self.client.status().await?.card.free))
    }

    async fn upload(
        &mut self,
        req: &UploadRequest<'_>,
        progress: &mut (dyn FnMut(u64) + Send),
        cancel: &AtomicBool,
    ) -> Result<()> {
        self.client.upload(req, progress, Some(cancel)).await?;
        Ok(())
    }

    async fn delete(&mut self, path: &str) -> Result<()> {
        match self.client.delete_file(path).await {
            // Already gone is what we wanted.
            Ok(_) | Err(DeviceError::Remote { code: ErrorCode::NotFound, .. }) => Ok(()),
            Err(e) => Err(e.into()),
        }
    }

    async fn commit(&mut self, added: &[String], removed: &[String]) -> Result<bool> {
        Ok(self.client.commit(added, removed).await?)
    }
}

/// A card mounted on this computer (the Q2 as a USB drive).
pub struct UsbTarget {
    root: PathBuf,
    manifest: Manifest,
}

#[derive(Serialize, Deserialize, Default)]
struct CommitFile {
    added: Vec<String>,
    removed: Vec<String>,
}

/// A mounted card that carries a Tether manifest.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct UsbCard {
    pub root: String,
    pub device_id: String,
}

/// Mounted cards with `.tether/manifest.json`: `/Volumes/*` on macOS, `/media/<user>/*` and `/run/media/<user>/*`
/// on Linux, local drive letters on Windows.
pub fn find_usb_cards() -> Vec<UsbCard> {
    let mut roots: Vec<PathBuf> = vec![];
    let list = |dir: &Path| -> Vec<PathBuf> {
        std::fs::read_dir(dir).map(|rd| rd.flatten().map(|e| e.path()).collect()).unwrap_or_default()
    };
    if cfg!(target_os = "macos") {
        roots.extend(list(Path::new("/Volumes")));
    } else if cfg!(windows) {
        roots.extend(windows_drives());
    } else {
        for base in ["/media", "/run/media"] {
            for user in list(Path::new(base)) {
                roots.extend(list(&user));
            }
        }
    }
    roots
        .into_iter()
        .filter_map(|root| {
            let m: Manifest = serde_json::from_slice(&std::fs::read(root.join(".tether/manifest.json")).ok()?).ok()?;
            Some(UsbCard { root: root.to_string_lossy().into_owned(), device_id: m.device_id })
        })
        .collect()
}

/// Drive letters that can hold the Q2's card: removable and fixed ones (USB card readers report either), never
/// network shares, optical drives or unused letters, which can each take seconds to answer. `C:` holds Windows.
#[cfg(windows)]
fn windows_drives() -> Vec<PathBuf> {
    use windows_sys::Win32::Storage::FileSystem::{GetDriveTypeW, GetLogicalDrives};
    use windows_sys::Win32::System::WindowsProgramming::{DRIVE_FIXED, DRIVE_REMOVABLE};
    // SAFETY: takes nothing, answers a bit per drive letter in use.
    let used = unsafe { GetLogicalDrives() };
    (b'D'..=b'Z')
        .filter(|l| used & (1u32 << (l - b'A')) != 0)
        .map(|l| format!("{}:\\", l as char))
        .filter(|root| {
            let wide: Vec<u16> = root.encode_utf16().chain([0]).collect();
            // SAFETY: a NUL-terminated UTF-16 string that outlives the call.
            let kind = unsafe { GetDriveTypeW(wide.as_ptr()) };
            kind == DRIVE_REMOVABLE || kind == DRIVE_FIXED
        })
        .map(PathBuf::from)
        .collect()
}

#[cfg(not(windows))]
fn windows_drives() -> Vec<PathBuf> {
    vec![]
}

impl UsbTarget {
    /// Opens a mounted card; it must carry `.tether/manifest.json` (the Q2 writes it when the link first runs).
    pub fn open(root: impl Into<PathBuf>) -> Result<UsbTarget> {
        let root = root.into();
        let bytes = std::fs::read(root.join(".tether/manifest.json"))
            .map_err(|e| Error::Invalid(format!("{} is not a Tether card ({e})", root.display())))?;
        let mut manifest: Manifest =
            serde_json::from_slice(&bytes).map_err(|e| Error::Invalid(format!("bad manifest: {e}")))?;
        // Files deleted from the card by hand aren't there to keep: they go again (the Q2 drops them too at its
        // next mount).
        manifest.files.retain(|f| root.join(&f.path).is_file());
        Ok(UsbTarget { root, manifest })
    }

    fn tether(&self, name: &str) -> PathBuf {
        self.root.join(".tether").join(name)
    }

    fn save_manifest(&mut self) -> Result<()> {
        self.manifest.generation += 1;
        let bytes = serde_json::to_vec(&self.manifest).map_err(std::io::Error::other)?;
        crate::write_atomic(&self.tether("manifest.json"), &bytes)?;
        Ok(())
    }

    fn managed(&self, path: &str) -> bool {
        self.manifest.files.iter().any(|f| f.path == path)
    }

    fn copy(&self, req: &UploadRequest<'_>, progress: &mut (dyn FnMut(u64) + Send), cancel: &AtomicBool) -> Result<()> {
        if self.root.join(req.path).exists() && !self.managed(req.path) {
            return Err(refused(409, ErrorCode::Conflict, "the path exists and is not managed"));
        }
        let dest = self.root.join(req.path);
        let dir = dest.parent().ok_or_else(|| Error::Invalid(format!("bad path {}", req.path)))?;
        std::fs::create_dir_all(dir)?;
        let tmp = dir.join(format!(".{}.tether-part", req.sha256));
        let result = (|| -> Result<()> {
            let mut src = std::fs::File::open(req.local)?;
            let mut out = std::fs::File::create(&tmp)?;
            let mut hash = Sha256::new();
            let mut buf = vec![0u8; 1 << 20];
            let mut done = 0u64;
            loop {
                if cancel.load(std::sync::atomic::Ordering::Relaxed) {
                    return Err(Error::Cancelled);
                }
                let n = src.read(&mut buf)?;
                if n == 0 {
                    break;
                }
                hash.update(&buf[..n]);
                out.write_all(&buf[..n])?;
                done += n as u64;
                progress(done);
            }
            out.sync_all()?;
            if hex::encode(hash.finalize()) != req.sha256 || done != req.size {
                return Err(refused(422, ErrorCode::HashMismatch, "the file's SHA-256 does not match"));
            }
            std::fs::rename(&tmp, &dest)?;
            Ok(())
        })();
        if result.is_err() {
            let _ = std::fs::remove_file(&tmp);
        }
        result
    }
}

impl Target for UsbTarget {
    fn device_id(&self) -> &str {
        &self.manifest.device_id
    }

    fn via(&self) -> &'static str {
        "usb"
    }

    async fn journal(&mut self, after: u64) -> Result<Vec<JournalEvent>> {
        let text = match std::fs::read_to_string(self.tether("journal.jsonl")) {
            Ok(t) => t,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(vec![]),
            Err(e) => return Err(e.into()),
        };
        let mut events: Vec<JournalEvent> = text
            .lines()
            .filter_map(|l| serde_json::from_str::<JournalEvent>(l).ok())
            .filter(|e| e.seq > after)
            .collect();
        events.sort_by_key(|e| e.seq);
        Ok(events)
    }

    async fn ack(&mut self, upto: u64) -> Result<()> {
        crate::write_atomic(
            &self.tether("journal-ack.json"),
            serde_json::json!({ "acked": upto }).to_string().as_bytes(),
        )?;
        Ok(())
    }

    async fn manifest(&mut self) -> Result<Manifest> {
        Ok(self.manifest.clone())
    }

    async fn free_space(&mut self) -> Result<Option<u64>> {
        Ok(fs4::available_space(&self.root).ok())
    }

    async fn upload(
        &mut self,
        req: &UploadRequest<'_>,
        progress: &mut (dyn FnMut(u64) + Send),
        cancel: &AtomicBool,
    ) -> Result<()> {
        self.copy(req, progress, cancel)?;
        self.manifest.files.retain(|f| f.path != req.path);
        self.manifest.files.push(ManifestFile {
            path: req.path.into(),
            size: req.size,
            sha256: req.sha256.into(),
            kind: req.kind,
            added: crate::db::now(),
        });
        self.save_manifest()
    }

    async fn delete(&mut self, path: &str) -> Result<()> {
        if !self.managed(path) {
            return Err(if self.root.join(path).exists() {
                refused(403, ErrorCode::NotManaged, "the desktop did not place this file")
            } else {
                refused(404, ErrorCode::NotFound, "no such file")
            });
        }
        let full = self.root.join(path);
        match std::fs::remove_file(&full) {
            Ok(()) => {}
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
            Err(e) => return Err(e.into()),
        }
        // Empty folders under Music/ and Podcasts/ go too (macOS litter like .DS_Store doesn't count).
        let mut dir = full.parent().map(Path::to_path_buf);
        while let Some(d) = dir {
            let rel = d.strip_prefix(&self.root).unwrap_or(&d).to_path_buf();
            if rel.components().count() < 2 || !(rel.starts_with("Music") || rel.starts_with("Podcasts")) {
                break;
            }
            let _ = std::fs::remove_file(d.join(".DS_Store"));
            if std::fs::remove_dir(&d).is_err() {
                break;
            }
            dir = d.parent().map(Path::to_path_buf);
        }
        self.manifest.files.retain(|f| f.path != path);
        self.save_manifest()
    }

    async fn commit(&mut self, added: &[String], removed: &[String]) -> Result<bool> {
        // A commit the Q2 hasn't applied yet (not ejected since) is merged with this one.
        let path = self.tether("commit.json");
        let mut c: CommitFile =
            std::fs::read(&path).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default();
        c.added.retain(|p| !removed.contains(p));
        c.removed.retain(|p| !added.contains(p));
        for p in added {
            if !c.added.contains(p) {
                c.added.push(p.clone());
            }
        }
        for p in removed {
            if !c.removed.contains(p) {
                c.removed.push(p.clone());
            }
        }
        crate::write_atomic(&path, &serde_json::to_vec(&c).map_err(std::io::Error::other)?)?;
        drop_apple_double(&self.root, added.iter().chain(removed).map(String::as_str));
        // The Q2 applies it when the drive is ejected, which the USB sync already tells the user.
        Ok(true)
    }
}

/// Removes the `._name` files macOS leaves beside what it writes on a FAT/exFAT card (AppleDouble: the file's
/// extended attributes), which the Q2 would take for songs: those of `paths` and their folders, and of the
/// `.tether` files. Only `._` files of names this sync wrote are touched.
pub fn drop_apple_double<'a>(root: &Path, paths: impl Iterator<Item = &'a str>) {
    let mut seen = std::collections::HashSet::new();
    let mut drop = |p: &Path| {
        if let (Some(dir), Some(name)) = (p.parent(), p.file_name())
            && seen.insert(p.to_path_buf())
        {
            let _ = std::fs::remove_file(dir.join(format!("._{}", name.to_string_lossy())));
        }
    };
    for rel in paths {
        let mut p = root.join(rel);
        while p.starts_with(root) && p != root {
            drop(&p);
            if !p.pop() {
                break;
            }
        }
    }
    for name in ["manifest.json", "commit.json", "journal-ack.json", "journal.jsonl", "incoming"] {
        drop(&root.join(".tether").join(name));
    }
    drop(&root.join(".tether"));
}
