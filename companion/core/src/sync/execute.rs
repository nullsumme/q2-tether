//! The executor: runs a sync against a [`Target`]. Order: take the journal (so what was played there counts), read
//! the manifest, plan, remove (freeing space first), add (music, podcasts, then playlists, whose M3U is written
//! from where the tracks actually landed), commit, re-read the manifest. Progress goes out as [`SyncEvent`]s.
//!
//! One file failing doesn't stop the others; a full card or a lost link stops the adds, and what was done is still
//! committed. A commit that fails is kept and sent with the next sync's.

use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

use serde::Serialize;

use super::journal::{self, ItemKind};
use super::paths::with_suffix;
use super::plan::{Plan, PlanAdd, PlanOptions, PlanRemove, Source, m3u, plan};
use super::state;
use super::target::Target;
use crate::device::{DeviceError, ErrorCode, UploadRequest};
use crate::error::{Error, Result};
use crate::library::{Library, TrackFilter};
use crate::podcasts::Podcasts;

/// Progress of a sync, for the UI.
#[derive(Clone, Debug, Serialize, PartialEq)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum SyncEvent {
    /// The journal was taken in.
    Journal {
        events: usize,
    },
    /// The plan this sync carries out, with every file in it so the UI can show the queue from the start.
    Planned {
        adds: usize,
        removes: usize,
        add_bytes: u64,
        remove_bytes: u64,
        /// The files that go over, in the order they are sent.
        add_files: Vec<PlanAdd>,
        /// The files that are removed (before the adds); empty when removes are held.
        remove_files: Vec<PlanRemove>,
    },
    Removing {
        index: usize,
        total: usize,
        path: String,
    },
    /// An episode is being downloaded for the Q2.
    Downloading {
        path: String,
        done: u64,
        total: Option<u64>,
    },
    /// Bytes of one file and of the whole sync.
    Uploading {
        index: usize,
        total: usize,
        path: String,
        title: String,
        done: u64,
        size: u64,
        overall_done: u64,
        overall_total: u64,
    },
    Uploaded {
        path: String,
    },
    /// A file that failed; the sync goes on.
    Failed {
        path: String,
        error: String,
    },
    Committing,
    Done {
        report: SyncReport,
    },
}

#[derive(Clone, Debug, Default, Serialize, PartialEq)]
pub struct SyncReport {
    pub via: String,
    pub journal_events: usize,
    pub added: Vec<String>,
    pub removed: Vec<String>,
    pub failed: Vec<(String, String)>,
    pub bytes: u64,
    /// Removes left for the user to confirm ("ask before removing").
    pub removes_held: usize,
    /// Stopped early (cancelled, card full, link lost).
    pub stopped: Option<String>,
    /// The files are on the card, but the Q2 puts them in its library later: it doesn't change its library while
    /// a song plays or a list is open.
    pub library_pending: bool,
}

#[derive(Clone, Copy, Debug, Serialize, serde::Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct SyncOptions {
    /// Carry out the plan's removes (false: only add; removes wait for the user).
    pub apply_removes: bool,
    pub plan: PlanOptions,
}

impl Default for SyncOptions {
    fn default() -> Self {
        SyncOptions { apply_removes: true, plan: PlanOptions::default() }
    }
}

/// What a sync needs from the app.
pub struct Context<'a> {
    pub lib: &'a Library,
    pub pods: &'a Podcasts,
    /// Where playlist files are written before upload.
    pub scratch: &'a Path,
    pub events: &'a (dyn Fn(SyncEvent) + Send + Sync),
    pub cancel: &'a AtomicBool,
    /// Goes up whenever what belongs on the Q2 changes (a switch, a playlist, the library). A running sync plans
    /// again between two files when it moved, so later changes join it instead of waiting for the next sync.
    pub changes: &'a AtomicU64,
}

/// One journal import at a time: a plan and a sync can take the journal at once, and both importing the same
/// events would log them twice and count their plays twice.
static IMPORTING: Mutex<()> = Mutex::new(());

/// Takes the journal and acknowledges it once it is in the library. Returns the number of events.
pub async fn take_journal<T: Target>(target: &mut T, cx: &Context<'_>) -> Result<usize> {
    let db = cx.lib.db();
    let device_id = target.device_id().to_string();
    let seen = state::journal_seen(db, &device_id)?;
    let events = target.journal(seen).await?;
    let imported = {
        let _one = IMPORTING.lock().unwrap_or_else(|e| e.into_inner());
        // Another take may have imported some of them while this one was fetching.
        let seen = state::journal_seen(db, &device_id)?;
        let fresh: Vec<_> = events.into_iter().filter(|e| e.seq > seen).collect();
        if fresh.is_empty() {
            return Ok(0);
        }
        let imported = journal::import(cx.lib, cx.pods, db, &device_id, &fresh)?;
        state::set_journal_seen(db, &device_id, imported.last)?;
        imported
    };
    target.ack(imported.last).await?;
    Ok(imported.events)
}

/// Takes the journal, reads the manifest and plans (what the device page shows before a sync).
pub async fn prepare<T: Target>(target: &mut T, cx: &Context<'_>, opts: PlanOptions) -> Result<Plan> {
    take_journal(target, cx).await?;
    let manifest = target.manifest().await?;
    let free = target.free_space().await?;
    plan(cx.lib, cx.pods, &manifest, free, opts)
}

/// What [`sync_needed`] found.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Needed {
    /// A sync would add, remove or commit something.
    pub sync: bool,
    /// Journal events taken (already in the library).
    pub journal_events: usize,
}

/// Whether a sync would do anything: takes the journal (so what happened on the Q2 lands in the library either
/// way), then looks for adds, removes it may carry out, or a commit a failed sync left to send.
pub async fn sync_needed<T: Target>(target: &mut T, cx: &Context<'_>, opts: SyncOptions) -> Result<Needed> {
    let journal_events = take_journal(target, cx).await?;
    let manifest = target.manifest().await?;
    let free = target.free_space().await?;
    let p = plan(cx.lib, cx.pods, &manifest, free, opts.plan)?;
    let key = format!("pending_commit/{}", target.device_id());
    let (added, removed): (Vec<String>, Vec<String>) = cx.lib.db().setting(&key)?.unwrap_or_default();
    let sync =
        !p.adds.is_empty() || (opts.apply_removes && !p.removes.is_empty()) || !added.is_empty() || !removed.is_empty();
    Ok(Needed { sync, journal_events })
}

/// A whole sync: [`prepare`], then [`execute`].
pub async fn sync<T: Target>(target: &mut T, cx: &Context<'_>, opts: SyncOptions) -> Result<SyncReport> {
    let journal_events = take_journal(target, cx).await?;
    (cx.events)(SyncEvent::Journal { events: journal_events });
    let seen = cx.changes.load(Ordering::Relaxed);
    let manifest = target.manifest().await?;
    let free = target.free_space().await?;
    let p = plan(cx.lib, cx.pods, &manifest, free, opts.plan)?;
    let mut report = run(target, cx, p, opts, seen).await?;
    report.journal_events = journal_events;
    Ok(report)
}

fn stop_reason(e: &Error) -> Option<String> {
    match e {
        Error::Cancelled | Error::Device(DeviceError::Cancelled) => Some("Cancelled".into()),
        Error::Device(DeviceError::Remote { code: ErrorCode::NoSpace, .. }) => Some("The Q2's card is full".into()),
        Error::Device(DeviceError::Remote { code: ErrorCode::CardMissing | ErrorCode::ShuttingDown, .. }) => {
            Some("The Q2 went away".into())
        }
        Error::Device(DeviceError::Transport(_)) => Some("Lost the connection to the Q2".into()),
        _ => None,
    }
}

/// Carries out a plan made from the target's current manifest.
pub async fn execute<T: Target>(target: &mut T, cx: &Context<'_>, p: &Plan, opts: SyncOptions) -> Result<SyncReport> {
    let seen = cx.changes.load(Ordering::Relaxed);
    run(target, cx, p.clone(), opts, seen).await
}

/// [`execute`], planning again from the card as it is now whenever [`Context::changes`] moves past `seen`: between
/// two files, and once more before the commit. Each plan goes out as a `Planned` event. What failed in this sync
/// isn't tried again in it.
async fn run<T: Target>(
    target: &mut T,
    cx: &Context<'_>,
    mut p: Plan,
    opts: SyncOptions,
    mut seen: u64,
) -> Result<SyncReport> {
    let db = cx.lib.db();
    let device_id = target.device_id().to_string();
    let mut report = SyncReport { via: target.via().into(), ..Default::default() };
    let emit = cx.events;
    let mut failed: HashSet<String> = HashSet::new();
    let mut failed_sources: HashSet<Source> = HashSet::new();
    // Over the whole sync, for the progress events.
    let (mut files_done, mut overall_done) = (0usize, 0u64);

    loop {
        emit(SyncEvent::Planned {
            adds: p.adds.len(),
            removes: p.removes.len(),
            add_bytes: p.add_bytes,
            remove_bytes: p.remove_bytes,
            add_files: p.adds.clone(),
            remove_files: if opts.apply_removes { p.removes.clone() } else { Vec::new() },
        });

        if opts.apply_removes {
            for (i, r) in p.removes.iter().enumerate() {
                if cx.cancel.load(Ordering::Relaxed) {
                    report.stopped = Some("Cancelled".into());
                    break;
                }
                emit(SyncEvent::Removing { index: i, total: p.removes.len(), path: r.path.clone() });
                match target.delete(&r.path).await {
                    Ok(()) => {
                        state::unlink_path(db, &device_id, &r.path)?;
                        // A file this sync sent and a later plan took back never reached the Q2's library.
                        let before = report.added.len();
                        report.added.retain(|a| *a != r.path);
                        if report.added.len() == before {
                            report.removed.push(r.path.clone());
                        }
                    }
                    Err(e) => {
                        if let Some(why) = stop_reason(&e) {
                            report.stopped = Some(why);
                            break;
                        }
                        emit(SyncEvent::Failed { path: r.path.clone(), error: e.to_string() });
                        report.failed.push((r.path.clone(), e.to_string()));
                        failed.insert(r.path.clone());
                    }
                }
            }
        } else {
            report.removes_held = p.removes.len();
        }

        let overall_total = overall_done + p.adds.iter().map(|a| a.size).sum::<u64>();
        let total = files_done + p.adds.len();
        if report.stopped.is_none() {
            for add in &p.adds {
                if cx.cancel.load(Ordering::Relaxed) {
                    report.stopped = Some("Cancelled".into());
                    break;
                }
                if cx.changes.load(Ordering::Relaxed) != seen {
                    break;
                }
                match place(target, cx, add, (files_done, total), (overall_done, overall_total)).await {
                    Ok((path, size)) => {
                        let (kind, id) = add.source.item();
                        state::link_item(db, &device_id, &path, kind, id)?;
                        emit(SyncEvent::Uploaded { path: path.clone() });
                        report.bytes += size;
                        report.removed.retain(|r| *r != path);
                        report.added.push(path);
                    }
                    Err(e) => {
                        if let Some(why) = stop_reason(&e) {
                            report.stopped = Some(why);
                            break;
                        }
                        emit(SyncEvent::Failed { path: add.path.clone(), error: e.to_string() });
                        report.failed.push((add.path.clone(), e.to_string()));
                        failed_sources.insert(add.source);
                    }
                }
                files_done += 1;
                overall_done += add.size;
            }
        }

        let now = cx.changes.load(Ordering::Relaxed);
        if report.stopped.is_some() || now == seen {
            break;
        }
        // Something changed while this ran: plan again from the card as it is now (what went over is on it).
        seen = now;
        let manifest = target.manifest().await?;
        let free = target.free_space().await?;
        p = plan(cx.lib, cx.pods, &manifest, free, opts.plan)?;
        p.adds.retain(|a| !failed_sources.contains(&a.source));
        p.removes.retain(|r| !failed.contains(&r.path));
        p.add_bytes = p.adds.iter().map(|a| a.size).sum();
        p.remove_bytes = p.removes.iter().map(|r| r.size).sum();
    }

    // A commit that failed last time is sent along with this one.
    let key = format!("pending_commit/{device_id}");
    let (mut added, mut removed): (Vec<String>, Vec<String>) = db.setting(&key)?.unwrap_or_default();
    added.retain(|p| !report.removed.contains(p));
    removed.retain(|p| !report.added.contains(p));
    added.extend(report.added.iter().cloned());
    removed.extend(report.removed.iter().cloned());
    if !added.is_empty() || !removed.is_empty() {
        emit(SyncEvent::Committing);
        match target.commit(&added, &removed).await {
            Ok(applied) => report.library_pending = !applied,
            Err(e) => {
                db.set_setting(&key, &(added, removed))?;
                return Err(e);
            }
        }
        db.set_setting(&key, &(Vec::<String>::new(), Vec::<String>::new()))?;
    }
    let manifest = target.manifest().await?;
    state::store_manifest(db, &manifest)?;
    state::settle_requests(db, &device_id)?;
    if report.stopped.is_none() {
        state::set_synced(db, &device_id)?;
    }
    emit(SyncEvent::Done { report: report.clone() });
    Ok(report)
}

/// The local file for an add, its size and hash: the track's file, the episode's download (fetched now if needed), or
/// the playlist written to the scratch folder from where its tracks are on the card.
async fn local_file(cx: &Context<'_>, device_id: &str, add: &PlanAdd) -> Result<(PathBuf, u64, String)> {
    match add.source {
        Source::Track(id) => {
            let t = cx.lib.track(id)?;
            let sha = cx.lib.track_sha256(id)?;
            let size = std::fs::metadata(&t.path)?.len();
            Ok((PathBuf::from(t.path), size, sha))
        }
        Source::Episode(id) => {
            let path = cx
                .pods
                .download(id, &mut |done, total| {
                    (cx.events)(SyncEvent::Downloading { path: add.path.clone(), done, total })
                })
                .await?;
            let e = cx.pods.episode(id)?;
            let sha = match e.sha256 {
                Some(s) => s,
                None => crate::sha256_file(&path)?,
            };
            Ok((path.clone(), std::fs::metadata(&path)?.len(), sha))
        }
        Source::Playlist(id) => {
            let tracks = cx.lib.tracks(&TrackFilter { playlist_id: Some(id), ..Default::default() })?;
            let on_card = state::linked(cx.lib.db(), device_id, ItemKind::Track)?;
            let content = m3u(&tracks, &|tid| on_card.get(&tid).cloned());
            std::fs::create_dir_all(cx.scratch)?;
            let path = cx.scratch.join(format!("playlist-{id}.m3u"));
            crate::write_atomic(&path, content.as_bytes())?;
            Ok((path, content.len() as u64, crate::device::sha256_hex(content.as_bytes())))
        }
    }
}

/// Uploads one add; a path taken by a file the desktop didn't place gets the next ` (n)` suffix.
async fn place<T: Target>(
    target: &mut T,
    cx: &Context<'_>,
    add: &PlanAdd,
    (index, total): (usize, usize),
    (overall_done, overall_total): (u64, u64),
) -> Result<(String, u64)> {
    let device_id = target.device_id().to_string();
    let (local, mut size, mut sha) = local_file(cx, &device_id, add).await?;
    let mut path = add.path.clone();
    let mut suffix = 2;
    let mut rehashed = false;
    loop {
        let result = {
            let req = UploadRequest {
                local: &local,
                path: &path,
                size,
                sha256: &sha,
                kind: add.kind,
                progress: Some((index + 1, total)),
            };
            let mut last = 0u64;
            let mut progress = |done: u64| {
                if done == size || done >= last + 2 * 1024 * 1024 || done < last {
                    last = done;
                    (cx.events)(SyncEvent::Uploading {
                        index,
                        total,
                        path: path.clone(),
                        title: add.title.clone(),
                        done,
                        size,
                        overall_done: overall_done + done.min(add.size),
                        overall_total,
                    });
                }
            };
            target.upload(&req, &mut progress, cx.cancel).await
        };
        match result {
            Ok(()) => return Ok((path, size)),
            Err(Error::Device(DeviceError::Remote { code: ErrorCode::Conflict, .. })) if suffix < 20 => {
                path = with_suffix(&add.path, suffix);
                suffix += 1;
            }
            // The file changed since it was hashed: hash again, once.
            Err(Error::Device(DeviceError::Remote { code: ErrorCode::HashMismatch, .. })) if !rehashed => {
                rehashed = true;
                size = std::fs::metadata(&local)?.len();
                sha = crate::sha256_file(&local)?;
            }
            Err(e) => return Err(e),
        }
    }
}
