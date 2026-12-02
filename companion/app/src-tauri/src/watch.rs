//! Keeps the library in step with its folders without the user asking: a quiet scan of every folder at launch, a
//! watcher that rescans a folder once its files have stopped changing for a few seconds, and a rescan of every folder
//! every two minutes for what file events miss (network shares written by another machine). Scans are incremental (see
//! `tether_core::library::scan`), so a rescan of an unchanged folder only walks it. Emits `library:changed`
//! (ScanReport) when a scan added, updated or removed tracks, and syncs the Q2 then ([`AppState::changed`]).

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use notify_debouncer_mini::notify::{RecommendedWatcher, RecursiveMode};
use notify_debouncer_mini::{DebounceEventResult, DebouncedEventBatch, DebouncedEventKind, Debouncer, new_debouncer};
use tauri::{AppHandle, Emitter, Manager};
use tether_core::library::{AUDIO_EXTENSIONS, ScanReport};
use tokio::sync::mpsc::{UnboundedSender, unbounded_channel};

use crate::state::AppState;

/// How long a folder's files must stay still before it is read again.
const SETTLE: Duration = Duration::from_secs(3);

/// Every folder is also read again this often: file events don't cover everything (a network share's changes made
/// by another machine, a drive connected after launch), and an unchanged folder is only walked.
const POLL: Duration = Duration::from_secs(120);

/// The watched folders (id, canonical path) and the queue of folders to rescan.
pub struct FolderWatch {
    debouncer: Mutex<Option<Debouncer<RecommendedWatcher>>>,
    roots: Arc<Mutex<Vec<(i64, PathBuf)>>>,
    queue: UnboundedSender<i64>,
}

impl FolderWatch {
    /// Starts the rescan loop and the watcher on every library folder, and queues all of them for the launch scan.
    pub fn start(app: &AppHandle) -> FolderWatch {
        let (queue, mut rx) = unbounded_channel::<i64>();
        let roots: Arc<Mutex<Vec<(i64, PathBuf)>>> = Arc::default();

        let (q, r) = (queue.clone(), roots.clone());
        let debouncer = new_debouncer(SETTLE, move |res: DebounceEventResult| {
            let roots = r.lock().unwrap();
            let ids: BTreeSet<i64> = match res {
                Ok(DebouncedEventBatch::Events(events)) => events
                    .iter()
                    // Still changing (a file being copied): its final event follows.
                    .filter(|e| e.kind == DebouncedEventKind::Any && matters(&e.path))
                    .filter_map(|e| folder_of(&roots, &e.path))
                    .collect(),
                Ok(_) => roots.iter().map(|(id, _)| *id).collect(),
                Err(e) => {
                    tracing::warn!("folder watcher: {e}");
                    BTreeSet::new()
                }
            };
            for id in ids {
                let _ = q.send(id);
            }
        })
        .map_err(|e| tracing::warn!("folder watcher can't start: {e}"))
        .ok();

        let watch = FolderWatch { debouncer: Mutex::new(debouncer), roots, queue };
        let st = app.state::<AppState>();
        for f in st.lib.folders().unwrap_or_default() {
            watch.add(f.id, &f.path);
            let _ = watch.queue.send(f.id);
        }

        let (q, r) = (watch.queue.clone(), watch.roots.clone());
        tauri::async_runtime::spawn(async move {
            loop {
                tokio::time::sleep(POLL).await;
                let ids: Vec<i64> = r.lock().unwrap().iter().map(|(id, _)| *id).collect();
                for id in ids {
                    let _ = q.send(id);
                }
            }
        });

        let app = app.clone();
        tauri::async_runtime::spawn(async move {
            while let Some(first) = rx.recv().await {
                // Gather what else arrives meanwhile (several folders at launch, or one change seen twice).
                tokio::time::sleep(Duration::from_millis(300)).await;
                let mut ids = BTreeSet::from([first]);
                while let Ok(id) = rx.try_recv() {
                    ids.insert(id);
                }
                let st = app.state::<AppState>();
                let (lib, lock) = (st.lib.clone(), st.scan_lock.clone());
                let report = tauri::async_runtime::spawn_blocking(move || {
                    let _scanning = lock.lock().unwrap_or_else(|e| e.into_inner());
                    let mut total = ScanReport::default();
                    for id in ids {
                        match lib.scan_folder(id, &mut |_| {}) {
                            Ok(r) => {
                                total.added += r.added;
                                total.updated += r.updated;
                                total.removed += r.removed;
                                total.unchanged += r.unchanged;
                                total.errors.extend(r.errors);
                            }
                            Err(e) => tracing::warn!("rescan of folder {id}: {e}"),
                        }
                    }
                    total
                })
                .await;
                match report {
                    Ok(r) if r.added + r.updated + r.removed > 0 => {
                        tracing::info!(
                            "library rescan: {} added, {} updated, {} removed",
                            r.added,
                            r.updated,
                            r.removed
                        );
                        let _ = app.emit("library:changed", &r);
                        st.changed(); // a switched-on album's new or changed files go on the Q2
                    }
                    Ok(_) => {}
                    Err(e) => tracing::warn!("library rescan: {e}"),
                }
            }
        });
        watch
    }

    /// Watches a folder just added to the library (its first scan is the UI's).
    pub fn add(&self, id: i64, path: &str) {
        let path = PathBuf::from(path);
        if let Some(d) = self.debouncer.lock().unwrap().as_mut()
            && let Err(e) = d.watcher().watch(&path, RecursiveMode::Recursive)
        {
            tracing::warn!("can't watch {}: {e}", path.display());
        }
        self.roots.lock().unwrap().push((id, path));
    }

    /// Stops watching a folder taken out of the library.
    pub fn remove(&self, id: i64) {
        let path = {
            let mut roots = self.roots.lock().unwrap();
            let Some(i) = roots.iter().position(|(r, _)| *r == id) else { return };
            roots.remove(i).1
        };
        if let Some(d) = self.debouncer.lock().unwrap().as_mut() {
            let _ = d.watcher().unwatch(&path);
        }
    }
}

/// The library folder a changed path is in.
fn folder_of(roots: &[(i64, PathBuf)], path: &Path) -> Option<i64> {
    roots.iter().filter(|(_, r)| path.starts_with(r)).max_by_key(|(_, r)| r.as_os_str().len()).map(|(id, _)| *id)
}

/// Whether a change can touch the library: not hidden files (.DS_Store, AppleDouble) or files that aren't audio.
/// A path that is gone may have been an audio file or a folder of them, so it counts.
fn matters(path: &Path) -> bool {
    if path.file_name().and_then(|n| n.to_str()).is_some_and(|n| n.starts_with('.')) {
        return false;
    }
    if path.is_file() {
        let ext = path.extension().and_then(|e| e.to_str()).map(str::to_ascii_lowercase);
        return ext.is_some_and(|e| AUDIO_EXTENSIONS.contains(&e.as_str()));
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn changes_map_to_their_folder() {
        let roots = vec![(1, PathBuf::from("/Music")), (2, PathBuf::from("/Volumes/Big/Music"))];
        assert_eq!(folder_of(&roots, Path::new("/Music/A/01.flac")), Some(1));
        assert_eq!(folder_of(&roots, Path::new("/Volumes/Big/Music")), Some(2));
        assert_eq!(folder_of(&roots, Path::new("/Musical/01.flac")), None);
    }

    #[test]
    fn hidden_and_non_audio_files_dont_matter() {
        let d = tempfile_dir();
        for n in ["01.flac", "cover.jpg", ".DS_Store"] {
            std::fs::write(d.join(n), b"x").unwrap();
        }
        assert!(matters(&d.join("01.flac")));
        assert!(!matters(&d.join("cover.jpg")));
        assert!(!matters(&d.join(".DS_Store")));
        assert!(matters(&d.join("gone.flac")));
        assert!(matters(&d));
        std::fs::remove_dir_all(&d).unwrap();
    }

    fn tempfile_dir() -> PathBuf {
        let d = std::env::temp_dir().join(format!("tether-watch-{}", std::process::id()));
        std::fs::create_dir_all(&d).unwrap();
        d
    }
}
