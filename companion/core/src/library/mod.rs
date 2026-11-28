//! The music library: folders the user added, indexed where they are (files are only ever read), with tracks,
//! albums, artists and playlists in the database, and what of it should be on the Q2 ("selections").
//!
//! Selections: an album, playlist or single track can be switched on. A track switched off inside an album that is
//! on stays off (the album shows as partly on). A track is wanted when its album is on and it isn't switched off,
//! when it is switched on itself, or when it is in a playlist that is on.

mod m3u;
mod scan;

use std::path::{Path, PathBuf};
use std::sync::Arc;

use rusqlite::{OptionalExtension, Row, params};
use serde::{Deserialize, Serialize};

use crate::db::{Db, now};
use crate::error::{Error, Result};

pub use scan::{AUDIO_EXTENSIONS, ScanProgress, ScanReport};

/// A folder in the library.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Folder {
    pub id: i64,
    pub path: String,
    pub tracks: i64,
}

/// Whether an album or playlist goes to the Q2.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum OnDevice {
    Off,
    /// Some of its tracks are wanted (switched on one by one, through a playlist, or some switched off).
    Partial,
    On,
}

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Album {
    pub id: i64,
    pub title: String,
    pub artist_id: i64,
    pub artist: String,
    pub year: Option<i64>,
    /// A cached or in-place image file.
    pub art: Option<String>,
    pub tracks: i64,
    pub duration_ms: i64,
    pub size: i64,
    pub on_device: OnDevice,
}

/// An album artist (artists only credited on tracks show through their albums).
#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Artist {
    pub id: i64,
    pub name: String,
    pub albums: i64,
    pub tracks: i64,
}

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Track {
    pub id: i64,
    pub path: String,
    pub album_id: i64,
    pub artist_id: i64,
    pub title: String,
    pub artist: String,
    pub album_artist: Option<String>,
    pub album: String,
    pub track_no: Option<i64>,
    pub disc_no: Option<i64>,
    pub disc_total: Option<i64>,
    pub year: Option<i64>,
    pub genre: Option<String>,
    pub duration_ms: Option<i64>,
    /// The file's extension, lowercase (`flac`, `m4a`, …).
    pub format: String,
    pub sample_rate: Option<i64>,
    pub bit_depth: Option<i64>,
    pub channels: Option<i64>,
    pub size: i64,
    pub art: Option<String>,
    pub play_count: i64,
    pub favourite: bool,
    pub last_played: Option<i64>,
    /// Wanted on the Q2 (see the module docs).
    pub wanted: bool,
}

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Playlist {
    pub id: i64,
    pub name: String,
    /// The M3U it was imported from.
    pub source: Option<String>,
    pub tracks: i64,
    pub on_device: bool,
}

/// What a selection is about.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", content = "id", rename_all = "snake_case")]
pub enum Item {
    Album(i64),
    Playlist(i64),
    Track(i64),
}

/// Which tracks to list.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct TrackFilter {
    pub album_id: Option<i64>,
    pub artist_id: Option<i64>,
    pub playlist_id: Option<i64>,
    /// Matches title, artist or album.
    pub search: Option<String>,
    pub limit: Option<i64>,
}

/// SQL for "track `t` is wanted on the Q2".
pub(crate) const WANTED: &str = "(
    (EXISTS (SELECT 1 FROM selections s WHERE s.kind = 'album' AND s.item_id = t.album_id AND s.on_device = 1)
     AND NOT EXISTS (SELECT 1 FROM selections s WHERE s.kind = 'track' AND s.item_id = t.id AND s.on_device = 0))
    OR EXISTS (SELECT 1 FROM selections s WHERE s.kind = 'track' AND s.item_id = t.id AND s.on_device = 1)
    OR EXISTS (SELECT 1 FROM playlist_items pi JOIN selections s ON s.kind = 'playlist' AND s.item_id = pi.playlist_id
               AND s.on_device = 1 WHERE pi.track_id = t.id))";

const TRACK_COLS: &str =
    "t.id, t.path, t.album_id, t.artist_id, t.title, t.artist, t.album_artist, t.album, t.track_no,
    t.disc_no, t.disc_total, t.year, t.genre, t.duration_ms, t.format, t.sample_rate, t.bit_depth, t.channels, t.size,
    t.art, t.play_count, t.favourite, t.last_played";

fn track_row(r: &Row) -> rusqlite::Result<Track> {
    Ok(Track {
        id: r.get(0)?,
        path: r.get(1)?,
        album_id: r.get(2)?,
        artist_id: r.get(3)?,
        title: r.get(4)?,
        artist: r.get(5)?,
        album_artist: r.get(6)?,
        album: r.get(7)?,
        track_no: r.get(8)?,
        disc_no: r.get(9)?,
        disc_total: r.get(10)?,
        year: r.get(11)?,
        genre: r.get(12)?,
        duration_ms: r.get(13)?,
        format: r.get(14)?,
        sample_rate: r.get(15)?,
        bit_depth: r.get(16)?,
        channels: r.get(17)?,
        size: r.get(18)?,
        art: r.get(19)?,
        play_count: r.get(20)?,
        favourite: r.get(21)?,
        last_played: r.get(22)?,
        wanted: r.get(23)?,
    })
}

fn on_device(selected: bool, wanted: i64, total: i64) -> OnDevice {
    match (selected, wanted) {
        (true, w) if w == total => OnDevice::On,
        (_, 0) => OnDevice::Off,
        _ => OnDevice::Partial,
    }
}

/// The library. Cheap to clone.
#[derive(Clone)]
pub struct Library {
    db: Arc<Db>,
    art_dir: PathBuf,
}

impl Library {
    /// `art_dir` is where embedded cover art is extracted to.
    pub fn new(db: Arc<Db>, art_dir: impl Into<PathBuf>) -> Library {
        Library { db, art_dir: art_dir.into() }
    }

    pub fn db(&self) -> &Arc<Db> {
        &self.db
    }

    pub fn folders(&self) -> Result<Vec<Folder>> {
        let c = self.db.conn();
        let mut st = c.prepare(
            "SELECT f.id, f.path, (SELECT COUNT(*) FROM tracks t WHERE t.folder_id = f.id) FROM folders f ORDER BY f.path",
        )?;
        let rows = st.query_map([], |r| Ok(Folder { id: r.get(0)?, path: r.get(1)?, tracks: r.get(2)? }))?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// Adds a folder (not scanned yet). A folder inside one already added, or the same one, is refused.
    pub fn add_folder(&self, path: impl AsRef<Path>) -> Result<Folder> {
        let path = std::fs::canonicalize(path.as_ref())?;
        if !path.is_dir() {
            return Err(Error::Invalid(format!("{} is not a folder", path.display())));
        }
        let p = path.to_string_lossy().into_owned();
        for f in self.folders()? {
            if Path::new(&p).starts_with(&f.path) {
                return Err(Error::Invalid(format!("{p} is already in the library (in {})", f.path)));
            }
        }
        let c = self.db.conn();
        c.execute("INSERT INTO folders (path, added) VALUES (?1, ?2)", params![p, now()])?;
        // Folders inside the new one merge into it.
        let id = c.last_insert_rowid();
        let inner: Vec<i64> = c
            .prepare("SELECT id FROM folders WHERE id != ?1 AND path LIKE ?2 ESCAPE '\\'")?
            .query_map(params![id, format!("{}/%", like_escape(&p))], |r| r.get(0))?
            .collect::<rusqlite::Result<_>>()?;
        for old in inner {
            c.execute("UPDATE tracks SET folder_id = ?1 WHERE folder_id = ?2", params![id, old])?;
            c.execute("DELETE FROM folders WHERE id = ?1", [old])?;
        }
        Ok(Folder { id, path: p, tracks: 0 })
    }

    /// Removes a folder and its tracks from the library (the files stay where they are).
    pub fn remove_folder(&self, id: i64) -> Result<()> {
        let c = self.db.conn();
        c.execute("DELETE FROM folders WHERE id = ?1", [id])?;
        scan::cleanup(&c)?;
        Ok(())
    }

    pub fn albums(&self) -> Result<Vec<Album>> {
        self.query_albums("", [])
    }

    pub fn album(&self, id: i64) -> Result<Album> {
        self.query_albums("WHERE a.id = ?1", [id])?.pop().ok_or_else(|| Error::NotFound(format!("album {id}")))
    }

    pub fn artist_albums(&self, artist_id: i64) -> Result<Vec<Album>> {
        self.query_albums("WHERE a.artist_id = ?1", [artist_id])
    }

    fn query_albums<P: rusqlite::Params>(&self, filter: &str, p: P) -> Result<Vec<Album>> {
        let c = self.db.conn();
        let sql = format!(
            "SELECT a.id, a.title, a.artist_id, ar.name, a.year, a.art,
                    COUNT(t.id), COALESCE(SUM(t.duration_ms), 0), COALESCE(SUM(t.size), 0),
                    EXISTS (SELECT 1 FROM selections s WHERE s.kind = 'album' AND s.item_id = a.id AND s.on_device = 1),
                    COALESCE(SUM({WANTED}), 0)
             FROM albums a JOIN artists ar ON ar.id = a.artist_id JOIN tracks t ON t.album_id = a.id
             {filter} GROUP BY a.id ORDER BY ar.name COLLATE NOCASE, a.year, a.title COLLATE NOCASE"
        );
        let mut st = c.prepare(&sql)?;
        let rows = st.query_map(p, |r| {
            let total: i64 = r.get(6)?;
            Ok(Album {
                id: r.get(0)?,
                title: r.get(1)?,
                artist_id: r.get(2)?,
                artist: r.get(3)?,
                year: r.get(4)?,
                art: r.get(5)?,
                tracks: total,
                duration_ms: r.get(7)?,
                size: r.get(8)?,
                on_device: on_device(r.get(9)?, r.get(10)?, total),
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn artists(&self) -> Result<Vec<Artist>> {
        let c = self.db.conn();
        let mut st = c.prepare(
            "SELECT ar.id, ar.name, COUNT(DISTINCT a.id), COUNT(t.id)
             FROM artists ar JOIN albums a ON a.artist_id = ar.id JOIN tracks t ON t.album_id = a.id
             GROUP BY ar.id ORDER BY ar.name COLLATE NOCASE",
        )?;
        let rows =
            st.query_map([], |r| Ok(Artist { id: r.get(0)?, name: r.get(1)?, albums: r.get(2)?, tracks: r.get(3)? }))?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// Tracks, in album order (disc, track number) or playlist order.
    pub fn tracks(&self, f: &TrackFilter) -> Result<Vec<Track>> {
        let mut wh = vec!["1".to_string()];
        let mut args: Vec<rusqlite::types::Value> = vec![];
        let mut from = "tracks t".to_string();
        let mut order =
            "t.album_artist COLLATE NOCASE, t.album COLLATE NOCASE, t.disc_no, t.track_no, t.title".to_string();
        if let Some(a) = f.album_id {
            args.push(a.into());
            wh.push(format!("t.album_id = ?{}", args.len()));
        }
        if let Some(a) = f.artist_id {
            args.push(a.into());
            let n = args.len();
            wh.push(format!("(t.artist_id = ?{n} OR t.album_id IN (SELECT id FROM albums WHERE artist_id = ?{n}))"));
        }
        if let Some(p) = f.playlist_id {
            args.push(p.into());
            from =
                format!("playlist_items pi JOIN tracks t ON t.id = pi.track_id AND pi.playlist_id = ?{}", args.len());
            order = "pi.pos".into();
        }
        if let Some(s) = f.search.as_deref().filter(|s| !s.trim().is_empty()) {
            args.push(format!("%{}%", like_escape(s.trim())).into());
            let n = args.len();
            wh.push(format!(
                "(t.title LIKE ?{n} ESCAPE '\\' OR t.artist LIKE ?{n} ESCAPE '\\' OR t.album LIKE ?{n} ESCAPE '\\')"
            ));
        }
        let limit = f.limit.map(|l| format!(" LIMIT {l}")).unwrap_or_default();
        let sql =
            format!("SELECT {TRACK_COLS}, {WANTED} FROM {from} WHERE {} ORDER BY {order}{limit}", wh.join(" AND "));
        let c = self.db.conn();
        let mut st = c.prepare(&sql)?;
        let rows = st.query_map(rusqlite::params_from_iter(args), track_row)?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn track(&self, id: i64) -> Result<Track> {
        let c = self.db.conn();
        c.query_row(&format!("SELECT {TRACK_COLS}, {WANTED} FROM tracks t WHERE t.id = ?1"), [id], track_row)
            .optional()?
            .ok_or_else(|| Error::NotFound(format!("track {id}")))
    }

    pub fn playlists(&self) -> Result<Vec<Playlist>> {
        let c = self.db.conn();
        let mut st = c.prepare(
            "SELECT p.id, p.name, p.source, (SELECT COUNT(*) FROM playlist_items i WHERE i.playlist_id = p.id),
                    EXISTS (SELECT 1 FROM selections s WHERE s.kind = 'playlist' AND s.item_id = p.id AND s.on_device = 1)
             FROM playlists p ORDER BY p.name COLLATE NOCASE",
        )?;
        let rows = st.query_map([], |r| {
            Ok(Playlist { id: r.get(0)?, name: r.get(1)?, source: r.get(2)?, tracks: r.get(3)?, on_device: r.get(4)? })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// Creates a playlist from track ids, in order.
    pub fn create_playlist(&self, name: &str, track_ids: &[i64]) -> Result<i64> {
        let mut c = self.db.conn();
        let tx = c.transaction()?;
        tx.execute("INSERT INTO playlists (name, created) VALUES (?1, ?2)", params![name, now()])?;
        let id = tx.last_insert_rowid();
        set_items(&tx, id, track_ids)?;
        tx.commit()?;
        Ok(id)
    }

    /// Replaces a playlist's tracks.
    pub fn set_playlist_tracks(&self, id: i64, track_ids: &[i64]) -> Result<()> {
        let mut c = self.db.conn();
        let tx = c.transaction()?;
        set_items(&tx, id, track_ids)?;
        tx.commit()?;
        Ok(())
    }

    pub fn rename_playlist(&self, id: i64, name: &str) -> Result<()> {
        self.db.conn().execute("UPDATE playlists SET name = ?1 WHERE id = ?2", params![name, id])?;
        Ok(())
    }

    pub fn delete_playlist(&self, id: i64) -> Result<()> {
        let c = self.db.conn();
        c.execute("DELETE FROM selections WHERE kind = 'playlist' AND item_id = ?1", [id])?;
        c.execute("DELETE FROM playlists WHERE id = ?1", [id])?;
        Ok(())
    }

    /// Imports an M3U/M3U8 (again: the playlist from the same file is replaced). Returns the playlist id and the
    /// entries that are not in the library.
    pub fn import_m3u(&self, path: impl AsRef<Path>) -> Result<(i64, Vec<String>)> {
        m3u::import(self, path.as_ref())
    }

    /// Switches an album, playlist or track on or off for the Q2.
    pub fn set_on_device(&self, item: Item, on: bool) -> Result<()> {
        let mut c = self.db.conn();
        let tx = c.transaction()?;
        let set = |kind: &str, id: i64, v: bool| {
            tx.execute(
                "INSERT INTO selections (kind, item_id, on_device) VALUES (?1, ?2, ?3)
                 ON CONFLICT(kind, item_id) DO UPDATE SET on_device = excluded.on_device",
                params![kind, id, v],
            )
        };
        let clear = |kind: &str, id: i64| {
            tx.execute("DELETE FROM selections WHERE kind = ?1 AND item_id = ?2", params![kind, id])
        };
        match item {
            Item::Album(id) => {
                // Either way the album starts clean: no per-track switches left.
                tx.execute(
                    "DELETE FROM selections WHERE kind = 'track' AND item_id IN (SELECT id FROM tracks WHERE album_id = ?1)",
                    [id],
                )?;
                if on {
                    set("album", id, true)?
                } else {
                    clear("album", id)?
                };
            }
            Item::Playlist(id) => {
                if on {
                    set("playlist", id, true)?
                } else {
                    clear("playlist", id)?
                };
            }
            Item::Track(id) => {
                let album_on: bool = tx.query_row(
                    "SELECT EXISTS (SELECT 1 FROM selections s JOIN tracks t ON t.album_id = s.item_id
                     WHERE s.kind = 'album' AND s.on_device = 1 AND t.id = ?1)",
                    [id],
                    |r| r.get(0),
                )?;
                match (album_on, on) {
                    (true, true) | (false, false) => clear("track", id)?,
                    (true, false) => set("track", id, false)?,
                    (false, true) => set("track", id, true)?,
                };
            }
        }
        tx.commit()?;
        Ok(())
    }

    /// Every wanted track with why it is wanted ("Album on", "In playlist …", "Track on").
    pub fn wanted_tracks(&self) -> Result<Vec<(Track, String)>> {
        let c = self.db.conn();
        let sql = format!(
            "SELECT {TRACK_COLS}, 1,
               CASE WHEN EXISTS (SELECT 1 FROM selections s WHERE s.kind = 'track' AND s.item_id = t.id AND s.on_device = 1)
                      THEN 'Track switched on'
                    WHEN EXISTS (SELECT 1 FROM selections s WHERE s.kind = 'album' AND s.item_id = t.album_id
                                 AND s.on_device = 1) THEN 'Album switched on'
                    ELSE 'In playlist ' || (SELECT p.name FROM playlist_items pi JOIN playlists p ON p.id = pi.playlist_id
                         JOIN selections s ON s.kind = 'playlist' AND s.item_id = p.id AND s.on_device = 1
                         WHERE pi.track_id = t.id LIMIT 1) END
             FROM tracks t WHERE {WANTED}
             ORDER BY COALESCE(t.album_artist, t.artist) COLLATE NOCASE, t.album COLLATE NOCASE, t.disc_no, t.track_no, t.id"
        );
        let mut st = c.prepare(&sql)?;
        let rows = st.query_map([], |r| Ok((track_row(r)?, r.get::<_, String>(24)?)))?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// The SHA-256 of a track's file, cached until the file's size or mtime changes.
    pub fn track_sha256(&self, id: i64) -> Result<String> {
        let (path, size, mtime, sha, key): (String, i64, i64, Option<String>, Option<String>) = self
            .db
            .conn()
            .query_row("SELECT path, size, mtime, sha256, sha_key FROM tracks WHERE id = ?1", [id], |r| {
                Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?))
            })?;
        let now_key = format!("{size}:{mtime}");
        if let (Some(sha), Some(k)) = (sha, key)
            && k == now_key
        {
            return Ok(sha);
        }
        let sha = crate::sha256_file(Path::new(&path))?;
        self.db
            .conn()
            .execute("UPDATE tracks SET sha256 = ?1, sha_key = ?2 WHERE id = ?3", params![sha, now_key, id])?;
        Ok(sha)
    }

    /// Adds plays to a track's count and moves its last-played time forward: the Q2's journal and the desktop
    /// player both count here.
    pub fn add_plays(&self, track_id: i64, count: i64, at: i64) -> Result<()> {
        self.db.conn().execute(
            "UPDATE tracks SET play_count = play_count + ?1, last_played = MAX(COALESCE(last_played, 0), ?2)
             WHERE id = ?3",
            params![count, at, track_id],
        )?;
        Ok(())
    }

    /// A track by its file path.
    pub fn track_by_path(&self, path: &str) -> Result<Option<i64>> {
        Ok(self.db.conn().query_row("SELECT id FROM tracks WHERE path = ?1", [path], |r| r.get(0)).optional()?)
    }

    /// Scans every folder (see [`ScanReport`]); unchanged files (same size and mtime) are not read again.
    pub fn scan(&self, progress: &mut dyn FnMut(&ScanProgress)) -> Result<ScanReport> {
        scan::scan(self, None, progress)
    }

    /// Scans one folder.
    pub fn scan_folder(&self, id: i64, progress: &mut dyn FnMut(&ScanProgress)) -> Result<ScanReport> {
        scan::scan(self, Some(id), progress)
    }
}

fn set_items(tx: &rusqlite::Transaction, id: i64, track_ids: &[i64]) -> Result<()> {
    tx.execute("DELETE FROM playlist_items WHERE playlist_id = ?1", [id])?;
    let mut ins = tx.prepare("INSERT INTO playlist_items (playlist_id, pos, track_id) VALUES (?1, ?2, ?3)")?;
    for (i, t) in track_ids.iter().enumerate() {
        ins.execute(params![id, i as i64, t])?;
    }
    Ok(())
}

pub(crate) fn like_escape(s: &str) -> String {
    s.replace('\\', "\\\\").replace('%', "\\%").replace('_', "\\_")
}
