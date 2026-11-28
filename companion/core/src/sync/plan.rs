//! The planner: what should be on the Q2 (library selections, podcast rules, the Q2's own requests) against what is
//! (its manifest), as a list of adds and removes with reasons and sizes.
//!
//! A file stays where it is once placed: an item already on the card keeps its path even if its tags change later
//! (a changed file is replaced at that path). New items get paths per [`super::paths`]. Managed files the
//! desktop has no record of (placed before a reset, or by another desktop) are left alone unless asked.

use std::collections::{HashMap, HashSet};

use serde::{Deserialize, Serialize};

use super::journal::ItemKind;
use super::paths::{MusicPathParts, PathSet, music_path, playlist_path, podcast_path};
use super::state;
use crate::device::{Kind, Manifest, ManifestFile};
use crate::error::Result;
use crate::library::{Library, Track, TrackFilter};
use crate::podcasts::{DeviceRule, PlayedRule, Podcasts, episode_extension};

/// Space kept free on the card (the Q2 refuses uploads that would leave less).
pub const RESERVE: u64 = 64 * 1024 * 1024;

/// What a planned file is.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(tag = "kind", content = "id", rename_all = "snake_case")]
pub enum Source {
    Track(i64),
    Episode(i64),
    Playlist(i64),
}

impl Source {
    pub fn item(self) -> (ItemKind, i64) {
        match self {
            Source::Track(id) => (ItemKind::Track, id),
            Source::Episode(id) => (ItemKind::Episode, id),
            Source::Playlist(id) => (ItemKind::Playlist, id),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct PlanAdd {
    pub path: String,
    pub kind: Kind,
    /// Bytes (an estimate from the feed for an episode not downloaded yet).
    pub size: u64,
    pub source: Source,
    /// "Artist – Title", "Show – Episode", the playlist's name.
    pub title: String,
    /// The album, show or "Playlists": for grouping in the UI.
    pub group: String,
    pub reason: String,
    /// A managed file at this path is replaced (the item changed).
    pub replaces: bool,
    /// The episode has to be downloaded first.
    pub needs_download: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct PlanRemove {
    pub path: String,
    pub kind: Kind,
    pub size: u64,
    pub title: Option<String>,
    pub group: Option<String>,
    pub reason: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Plan {
    pub device_id: String,
    /// The manifest generation the plan was made from.
    pub generation: u64,
    pub adds: Vec<PlanAdd>,
    pub removes: Vec<PlanRemove>,
    /// Files that stay.
    pub keep: usize,
    pub keep_bytes: u64,
    pub add_bytes: u64,
    pub remove_bytes: u64,
    /// Free space on the card now, when known.
    pub free: Option<u64>,
    /// Whether the adds fit (after the removes, keeping [`RESERVE`] free).
    pub fits: bool,
    /// Managed files the desktop knows nothing about, left alone.
    pub untracked: Vec<String>,
}

impl Plan {
    pub fn is_empty(&self) -> bool {
        self.adds.is_empty() && self.removes.is_empty()
    }
}

#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct PlanOptions {
    /// Also remove managed files the desktop has no record of.
    pub remove_untracked: bool,
}

/// An M3U for the Q2: absolute card paths (`/mnt/mmc/…`) of the tracks that have one, in order.
pub fn m3u(tracks: &[Track], path_of: &dyn Fn(i64) -> Option<String>) -> String {
    let mut out = String::from("#EXTM3U\n");
    for t in tracks {
        if let Some(p) = path_of(t.id) {
            let secs = t.duration_ms.map(|d| d / 1000).unwrap_or(-1);
            out.push_str(&format!("#EXTINF:{secs},{} - {}\n/mnt/mmc/{p}\n", t.artist, t.title));
        }
    }
    out
}

pub(crate) fn track_parts(t: &Track) -> MusicPathParts<'_> {
    MusicPathParts {
        album_artist: t.album_artist.as_deref(),
        artist: &t.artist,
        album: &t.album,
        disc_no: t.disc_no,
        disc_total: t.disc_total,
        track_no: t.track_no,
        title: &t.title,
        ext: &t.format,
    }
}

struct Builder<'a> {
    lib: &'a Library,
    device_id: &'a str,
    files: HashMap<&'a str, &'a ManifestFile>,
    items: HashMap<String, (ItemKind, i64)>,
    by_item: HashMap<(ItemKind, i64), String>,
    taken: PathSet,
    keep: HashSet<String>,
    adds: Vec<PlanAdd>,
}

/// Where an item goes: kept at a path, replaced at a path, or added at a new one.
enum Placement {
    Keep(String),
    Replace(String),
    New(String),
}

impl Builder<'_> {
    /// Decides an item's placement. `same` tells whether a manifest file holds this item's current bytes.
    fn place(
        &mut self,
        item: (ItemKind, i64),
        desired: &str,
        same: &mut dyn FnMut(&ManifestFile) -> Result<bool>,
    ) -> Result<Placement> {
        if let Some(p) = self.by_item.get(&item).cloned() {
            let f = self.files[p.as_str()];
            return Ok(if same(f)? { Placement::Keep(p) } else { Placement::Replace(p) });
        }
        // A managed file at the wanted path that nothing claims: adopt it if it holds these bytes.
        if let Some(f) = self.files.get(desired).copied()
            && !self.items.contains_key(desired)
            && same(f)?
        {
            state::link_item(self.lib.db(), self.device_id, desired, item.0, item.1)?;
            self.items.insert(desired.to_string(), item);
            return Ok(Placement::Keep(desired.to_string()));
        }
        Ok(Placement::New(self.taken.claim(desired)))
    }

    /// Records a placement; returns the item's card path.
    #[allow(clippy::too_many_arguments)]
    fn record(
        &mut self,
        pl: Placement,
        kind: Kind,
        size: u64,
        source: Source,
        title: String,
        group: String,
        reason: &str,
        needs_download: bool,
    ) -> String {
        let (path, replaces) = match pl {
            Placement::Keep(p) => {
                self.keep.insert(p.clone());
                return p;
            }
            Placement::Replace(p) => (p, true),
            Placement::New(p) => (p, false),
        };
        self.keep.insert(path.clone());
        self.adds.push(PlanAdd {
            path: path.clone(),
            kind,
            size,
            source,
            title,
            group,
            reason: if replaces { "Changed on this computer".into() } else { reason.into() },
            replaces,
            needs_download,
        });
        path
    }
}

/// Plans a sync of `device_id` given its manifest and free space.
pub fn plan(lib: &Library, pods: &Podcasts, manifest: &Manifest, free: Option<u64>, opts: PlanOptions) -> Result<Plan> {
    let db = lib.db().clone();
    let device_id = manifest.device_id.as_str();
    state::store_manifest(&db, manifest)?;
    let items = state::items(&db, device_id)?;
    let mut b = Builder {
        lib,
        device_id,
        files: manifest.files.iter().map(|f| (f.path.as_str(), f)).collect(),
        by_item: items.iter().map(|(p, i)| (*i, p.clone())).collect(),
        items,
        taken: PathSet::default(),
        keep: HashSet::new(),
        adds: vec![],
    };
    for f in &manifest.files {
        b.taken.insert(&f.path);
    }

    // Music.
    let mut track_paths: HashMap<i64, String> = HashMap::new();
    for (t, reason) in lib.wanted_tracks()? {
        let desired = music_path(&track_parts(&t));
        let (size, id) = (t.size as u64, t.id);
        let pl =
            b.place((ItemKind::Track, id), &desired, &mut |f| Ok(f.size == size && lib.track_sha256(id)? == f.sha256))?;
        let title = format!("{} – {}", t.artist, t.title);
        let group = format!("{} – {}", t.album_artist.as_deref().unwrap_or(&t.artist), t.album);
        let path = b.record(pl, Kind::Music, size, Source::Track(id), title, group, &reason, false);
        track_paths.insert(id, path);
    }

    // Podcasts.
    let on_device: HashSet<i64> =
        b.by_item.keys().filter(|(k, _)| *k == ItemKind::Episode).map(|(_, id)| *id).collect();
    for w in pods.wanted_on_device(&on_device)? {
        let e = &w.episode;
        let local = e.local_path.as_deref().filter(|p| std::path::Path::new(p).exists());
        let ext = local
            .and_then(|p| std::path::Path::new(p).extension()?.to_str().map(str::to_ascii_lowercase))
            .unwrap_or_else(|| episode_extension(&e.url, e.mime.as_deref()));
        let desired = podcast_path(&w.show, e.number, e.published, &e.title, &ext);
        let sha = e.sha256.clone();
        let pl = b.place((ItemKind::Episode, e.id), &desired, &mut |f| {
            // Episodes don't change once published: a placed one stays unless its download differs.
            Ok(sha.as_deref().is_none_or(|s| s == f.sha256))
        })?;
        let size =
            e.size.or_else(|| local.and_then(|p| std::fs::metadata(p).ok()).map(|m| m.len() as i64)).unwrap_or(0);
        let title = format!("{} – {}", w.show, e.title);
        b.record(
            pl,
            Kind::Podcast,
            size.max(0) as u64,
            Source::Episode(e.id),
            title,
            w.show.clone(),
            &w.reason,
            local.is_none(),
        );
    }

    // Playlists, built from the paths their tracks have (or will have).
    for p in lib.playlists()?.into_iter().filter(|p| p.on_device) {
        let tracks = lib.tracks(&TrackFilter { playlist_id: Some(p.id), ..Default::default() })?;
        let content = m3u(&tracks, &|id| track_paths.get(&id).cloned());
        let sha = crate::device::sha256_hex(content.as_bytes());
        let desired = playlist_path(&p.name);
        let pl = match b.by_item.get(&(ItemKind::Playlist, p.id)).cloned() {
            // Renamed: the new name gets a new file and the old one goes.
            Some(old) if old != desired => Placement::New(b.taken.claim(&desired)),
            _ => b.place((ItemKind::Playlist, p.id), &desired, &mut |f| Ok(f.sha256 == sha))?,
        };
        let reason = "Playlist switched on";
        b.record(
            pl,
            Kind::Playlist,
            content.len() as u64,
            Source::Playlist(p.id),
            p.name.clone(),
            "Playlists".into(),
            reason,
            false,
        );
    }

    // Removes: managed files not kept.
    let pending = state::pending_removals(&db, device_id)?;
    let mut removes = vec![];
    let mut untracked = vec![];
    let mut keep = 0;
    let mut keep_bytes = 0;
    for f in &manifest.files {
        if b.keep.contains(&f.path) {
            if !b.adds.iter().any(|a| a.path == f.path) {
                keep += 1;
                keep_bytes += f.size;
            }
            continue;
        }
        let Some(&(kind, id)) = b.items.get(&f.path) else {
            if opts.remove_untracked {
                removes.push(PlanRemove {
                    path: f.path.clone(),
                    kind: f.kind,
                    size: f.size,
                    title: None,
                    group: None,
                    reason: "Not in this library".into(),
                });
            } else {
                untracked.push(f.path.clone());
            }
            continue;
        };
        let asked = pending.iter().any(|r| *r == f.path || (r.ends_with('/') && f.path.starts_with(r.as_str())));
        let (title, group, reason) = describe_removal(lib, pods, kind, id, asked)?;
        removes.push(PlanRemove { path: f.path.clone(), kind: f.kind, size: f.size, title, group, reason });
    }

    let add_bytes: u64 = b.adds.iter().map(|a| a.size).sum();
    let replaced: u64 =
        b.adds.iter().filter(|a| a.replaces).filter_map(|a| b.files.get(a.path.as_str())).map(|f| f.size).sum();
    let remove_bytes: u64 = removes.iter().map(|r| r.size).sum();
    let fits = free.is_none_or(|free| add_bytes + RESERVE <= free + remove_bytes + replaced);
    Ok(Plan {
        device_id: device_id.into(),
        generation: manifest.generation,
        adds: b.adds,
        removes,
        keep,
        keep_bytes,
        add_bytes,
        remove_bytes,
        free,
        fits,
        untracked,
    })
}

/// Title, group and reason for a file leaving the card.
fn describe_removal(
    lib: &Library,
    pods: &Podcasts,
    kind: ItemKind,
    id: i64,
    asked: bool,
) -> Result<(Option<String>, Option<String>, String)> {
    let asked_reason = || "Removed on the Q2".to_string();
    Ok(match kind {
        ItemKind::Track => match lib.track(id) {
            Ok(t) => (
                Some(format!("{} – {}", t.artist, t.title)),
                Some(format!("{} – {}", t.album_artist.as_deref().unwrap_or(&t.artist), t.album)),
                if asked { asked_reason() } else { "Switched off".into() },
            ),
            Err(_) => (None, None, "No longer in the library".into()),
        },
        ItemKind::Episode => match pods.episode(id) {
            Ok(e) => {
                let show = pods.show(e.show_id)?;
                let reason = if asked || e.pinned < 0 {
                    asked_reason()
                } else if e.played && show.rules.played == PlayedRule::Remove {
                    "Played on the Q2".into()
                } else {
                    match show.rules.device {
                        DeviceRule::LatestUnplayed => format!("Not in the latest {} unplayed", show.rules.device_n),
                        DeviceRule::Latest => format!("Not in the latest {}", show.rules.device_n),
                        DeviceRule::AllDownloaded => "No longer downloaded".into(),
                        DeviceRule::None => "Show switched off".into(),
                    }
                };
                (Some(format!("{} – {}", show.title, e.title)), Some(show.title), reason)
            }
            Err(_) => (None, None, "Unsubscribed".into()),
        },
        ItemKind::Playlist => match lib.playlists()?.into_iter().find(|p| p.id == id) {
            Some(p) => (
                Some(p.name),
                Some("Playlists".into()),
                if asked { asked_reason() } else { "Switched off or renamed".into() },
            ),
            None => (None, Some("Playlists".into()), "Playlist deleted".into()),
        },
    })
}
