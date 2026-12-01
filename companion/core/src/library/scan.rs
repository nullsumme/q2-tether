//! Scanning folders: find audio files, read tags and properties with lofty, extract cover art, and write the
//! results in batches. Files whose size and mtime match the database are skipped; files that are gone are dropped.

use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};

use lofty::prelude::*;
use lofty::tag::ItemKey;
use rusqlite::{Connection, OptionalExtension, params};
use serde::Serialize;
use walkdir::WalkDir;

use super::Library;
use crate::error::Result;

/// The extensions indexed (the Q2 plays these).
pub const AUDIO_EXTENSIONS: &[&str] = &[
    "flac", "mp3", "m4a", "mp4", "aac", "alac", "wav", "aif", "aiff", "ogg", "oga", "opus", "ape", "wv", "dsf", "dff",
];

/// Folder art looked for next to tracks without embedded art, in this order.
const FOLDER_ART: &[&str] = &["cover", "folder", "front", "album", "albumart"];

const BATCH: usize = 200;

#[derive(Clone, Debug, Serialize)]
pub struct ScanProgress {
    pub folder: String,
    pub done: usize,
    pub total: usize,
}

#[derive(Clone, Debug, Default, Serialize, PartialEq, Eq)]
pub struct ScanReport {
    pub added: usize,
    pub updated: usize,
    pub removed: usize,
    pub unchanged: usize,
    /// Files that could not be read, with why.
    pub errors: Vec<(String, String)>,
}

/// What a file's tags and properties say.
#[derive(Debug, Default)]
struct Meta {
    title: String,
    artist: String,
    album_artist: Option<String>,
    album: String,
    track_no: Option<u32>,
    disc_no: Option<u32>,
    disc_total: Option<u32>,
    year: Option<u32>,
    genre: Option<String>,
    duration_ms: Option<i64>,
    sample_rate: Option<u32>,
    bit_depth: Option<u8>,
    channels: Option<u8>,
    art: Option<String>,
}

struct Found {
    path: String,
    size: u64,
    mtime: i64,
    existing: Option<i64>,
}

pub(super) fn scan(lib: &Library, only: Option<i64>, progress: &mut dyn FnMut(&ScanProgress)) -> Result<ScanReport> {
    let mut report = ScanReport::default();
    for folder in lib.folders()?.into_iter().filter(|f| only.is_none_or(|id| id == f.id)) {
        scan_folder(lib, folder.id, &folder.path, &mut report, progress)?;
    }
    cleanup(&lib.db.conn())?;
    Ok(report)
}

fn mtime(m: &std::fs::Metadata) -> i64 {
    m.modified()
        .ok()
        .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0)
}

fn is_audio(p: &Path) -> bool {
    let hidden = p.file_name().and_then(|n| n.to_str()).is_none_or(|n| n.starts_with('.'));
    let ext = p.extension().and_then(|e| e.to_str()).map(str::to_ascii_lowercase);
    !hidden && ext.is_some_and(|e| AUDIO_EXTENSIONS.contains(&e.as_str()))
}

fn scan_folder(
    lib: &Library,
    folder_id: i64,
    root: &str,
    report: &mut ScanReport,
    progress: &mut dyn FnMut(&ScanProgress),
) -> Result<()> {
    // A folder on a drive that isn't connected: keep its tracks rather than drop them all.
    if !Path::new(root).is_dir() {
        report.errors.push((root.to_string(), "the folder isn't there (is its drive connected?)".into()));
        return Ok(());
    }
    let known: HashMap<String, (i64, i64, i64)> = {
        let c = lib.db.conn();
        let mut st = c.prepare("SELECT path, id, size, mtime FROM tracks WHERE folder_id = ?1")?;
        let rows = st.query_map([folder_id], |r| Ok((r.get(0)?, (r.get(1)?, r.get(2)?, r.get(3)?))))?;
        rows.collect::<rusqlite::Result<_>>()?
    };
    let mut seen = HashSet::new();
    let mut todo = vec![];
    for entry in WalkDir::new(root)
        .follow_links(true)
        .sort_by_file_name()
        .into_iter()
        .filter_entry(|e| e.depth() == 0 || !e.file_name().to_str().is_some_and(|n| n.starts_with('.')))
    {
        let Ok(entry) = entry else { continue };
        if !entry.file_type().is_file() || !is_audio(entry.path()) {
            continue;
        }
        let Ok(md) = entry.metadata() else { continue };
        let path = entry.path().to_string_lossy().into_owned();
        seen.insert(path.clone());
        let (size, mtime) = (md.len(), mtime(&md));
        match known.get(&path) {
            Some(&(_, s, m)) if s == size as i64 && m == mtime => report.unchanged += 1,
            k => todo.push(Found { path, size, mtime, existing: k.map(|k| k.0) }),
        }
    }

    let total = todo.len();
    let mut folder_art: HashMap<PathBuf, Option<String>> = HashMap::new();
    for (n, batch) in todo.chunks(BATCH).enumerate() {
        let metas: Vec<(&Found, Result<Meta, String>)> =
            batch.iter().map(|f| (f, read_meta(Path::new(&f.path), &lib.art_dir, &mut folder_art))).collect();
        let mut c = lib.db.conn();
        let tx = c.transaction()?;
        for (f, meta) in metas {
            match meta {
                Ok(m) => {
                    write_track(&tx, folder_id, f, &m)?;
                    if f.existing.is_some() { report.updated += 1 } else { report.added += 1 }
                }
                Err(e) => report.errors.push((f.path.clone(), e)),
            }
        }
        tx.commit()?;
        drop(c);
        progress(&ScanProgress { folder: root.to_string(), done: (n * BATCH + batch.len()).min(total), total });
    }

    // Every file gone at once is far likelier an unmounted share (an empty mount point) than a deliberate wipe:
    // keep the tracks; removing the folder from the library drops them.
    if seen.is_empty() && !known.is_empty() {
        report.errors.push((root.to_string(), "the folder is empty (is its drive connected?)".into()));
        return Ok(());
    }
    let gone: Vec<i64> = known.iter().filter(|(p, _)| !seen.contains(*p)).map(|(_, v)| v.0).collect();
    if !gone.is_empty() {
        let mut c = lib.db.conn();
        let tx = c.transaction()?;
        for id in &gone {
            tx.execute("DELETE FROM tracks WHERE id = ?1", [id])?;
        }
        tx.commit()?;
        report.removed += gone.len();
    }
    Ok(())
}

fn non_empty(s: Option<std::borrow::Cow<'_, str>>) -> Option<String> {
    s.map(|s| s.trim().to_string()).filter(|s| !s.is_empty())
}

fn read_meta(path: &Path, art_dir: &Path, folder_art: &mut HashMap<PathBuf, Option<String>>) -> Result<Meta, String> {
    let stem = path.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
    let dir = path.parent().unwrap_or(Path::new(""));
    let dir_name = dir.file_name().map(|s| s.to_string_lossy().into_owned());
    let mut m = Meta::default();
    let ext = path.extension().and_then(|e| e.to_str()).unwrap_or("").to_ascii_lowercase();
    // DSD files aren't read by lofty: they are indexed by name.
    if !matches!(ext.as_str(), "dsf" | "dff") {
        let tagged = lofty::read_from_path(path).map_err(|e| e.to_string())?;
        let p = tagged.properties();
        m.duration_ms = Some(p.duration().as_millis() as i64).filter(|d| *d > 0);
        m.sample_rate = p.sample_rate();
        m.bit_depth = p.bit_depth();
        m.channels = p.channels();
        if let Some(t) = tagged.primary_tag().or_else(|| tagged.first_tag()) {
            m.title = non_empty(t.title()).unwrap_or_default();
            m.artist = non_empty(t.artist()).unwrap_or_default();
            m.album = non_empty(t.album()).unwrap_or_default();
            m.album_artist =
                t.get_string(ItemKey::AlbumArtist).map(str::trim).filter(|s| !s.is_empty()).map(Into::into);
            m.genre = non_empty(t.genre());
            m.track_no = t.track();
            m.disc_no = t.disk();
            m.disc_total = t.disk_total();
            m.year = t.date().map(|d| u32::from(d.year)).filter(|y| *y > 0);
            let pic = t
                .pictures()
                .iter()
                .find(|p| p.pic_type() == lofty::picture::PictureType::CoverFront)
                .or_else(|| t.pictures().first());
            if let Some(pic) = pic {
                m.art = save_art(art_dir, pic.data(), pic.mime_type().map(|m| m.as_str()));
            }
        }
    }
    if m.title.is_empty() {
        m.title = stem;
    }
    if m.artist.is_empty() {
        m.artist = m.album_artist.clone().unwrap_or_else(|| "Unknown Artist".into());
    }
    if m.album.is_empty() {
        m.album = dir_name.unwrap_or_else(|| "Unknown Album".into());
    }
    if m.art.is_none() {
        m.art = folder_art.entry(dir.to_path_buf()).or_insert_with(|| find_folder_art(dir)).clone();
    }
    Ok(m)
}

/// Writes embedded art to the cache once, named by its hash.
fn save_art(art_dir: &Path, data: &[u8], mime: Option<&str>) -> Option<String> {
    if data.is_empty() {
        return None;
    }
    let ext = match mime {
        Some("image/png") => "png",
        Some("image/gif") => "gif",
        Some("image/bmp") => "bmp",
        _ if data.starts_with(b"\x89PNG") => "png",
        _ => "jpg",
    };
    let name = format!("{}.{ext}", &crate::device::sha256_hex(data)[..32]);
    let path = art_dir.join(name);
    if !path.exists() {
        std::fs::create_dir_all(art_dir).ok()?;
        crate::write_atomic(&path, data).ok()?;
    }
    Some(path.to_string_lossy().into_owned())
}

fn find_folder_art(dir: &Path) -> Option<String> {
    let mut images: Vec<(usize, PathBuf)> = std::fs::read_dir(dir)
        .ok()?
        .flatten()
        .filter_map(|e| {
            let p = e.path();
            let ext = p.extension()?.to_str()?.to_ascii_lowercase();
            if !matches!(ext.as_str(), "jpg" | "jpeg" | "png") {
                return None;
            }
            let stem = p.file_stem()?.to_str()?.to_ascii_lowercase();
            let rank = FOLDER_ART.iter().position(|n| stem == *n || (*n == "albumart" && stem.starts_with(n)))?;
            Some((rank, p))
        })
        .collect();
    images.sort();
    images.first().map(|(_, p)| p.to_string_lossy().into_owned())
}

fn artist_id(tx: &Connection, name: &str) -> rusqlite::Result<i64> {
    tx.execute("INSERT INTO artists (name) VALUES (?1) ON CONFLICT(name) DO NOTHING", [name])?;
    tx.query_row("SELECT id FROM artists WHERE name = ?1", [name], |r| r.get(0))
}

fn write_track(tx: &Connection, folder_id: i64, f: &Found, m: &Meta) -> rusqlite::Result<()> {
    let album_artist = m.album_artist.as_deref().unwrap_or(&m.artist);
    let aa = artist_id(tx, album_artist)?;
    let ta = if album_artist == m.artist { aa } else { artist_id(tx, &m.artist)? };
    tx.execute(
        "INSERT INTO albums (title, artist_id) VALUES (?1, ?2) ON CONFLICT(title, artist_id) DO NOTHING",
        params![m.album, aa],
    )?;
    let album: i64 =
        tx.query_row("SELECT id FROM albums WHERE title = ?1 AND artist_id = ?2", params![m.album, aa], |r| r.get(0))?;
    let format = Path::new(&f.path).extension().and_then(|e| e.to_str()).unwrap_or("").to_ascii_lowercase();
    let existing: Option<i64> =
        tx.query_row("SELECT id FROM tracks WHERE path = ?1", [&f.path], |r| r.get(0)).optional()?;
    let values = params![
        f.path,
        folder_id,
        album,
        ta,
        m.title,
        m.artist,
        m.album_artist,
        m.album,
        m.track_no,
        m.disc_no,
        m.disc_total,
        m.year,
        m.genre,
        m.duration_ms,
        format,
        m.sample_rate,
        m.bit_depth,
        m.channels,
        f.size as i64,
        f.mtime,
        m.art
    ];
    match existing {
        Some(id) => tx.execute(
            &format!(
                "UPDATE tracks SET path = ?1, folder_id = ?2, album_id = ?3, artist_id = ?4, title = ?5, artist = ?6,
                 album_artist = ?7, album = ?8, track_no = ?9, disc_no = ?10, disc_total = ?11, year = ?12, genre = ?13,
                 duration_ms = ?14, format = ?15, sample_rate = ?16, bit_depth = ?17, channels = ?18, size = ?19,
                 mtime = ?20, art = ?21 WHERE id = {id}"
            ),
            values,
        )?,
        None => tx.execute(
            "INSERT INTO tracks (path, folder_id, album_id, artist_id, title, artist, album_artist, album, track_no,
             disc_no, disc_total, year, genre, duration_ms, format, sample_rate, bit_depth, channels, size, mtime, art)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18, ?19, ?20, ?21)",
            values,
        )?,
    };
    Ok(())
}

/// Drops albums and artists left without tracks and selections pointing at nothing, and refreshes album years
/// and art from their tracks.
pub(super) fn cleanup(c: &Connection) -> rusqlite::Result<()> {
    c.execute_batch(
        "DELETE FROM albums WHERE id NOT IN (SELECT album_id FROM tracks);
         DELETE FROM artists WHERE id NOT IN (SELECT artist_id FROM tracks) AND id NOT IN (SELECT artist_id FROM albums);
         DELETE FROM selections WHERE kind = 'album' AND item_id NOT IN (SELECT id FROM albums);
         DELETE FROM selections WHERE kind = 'track' AND item_id NOT IN (SELECT id FROM tracks);
         UPDATE albums SET
           year = (SELECT MAX(year) FROM tracks t WHERE t.album_id = albums.id),
           art = (SELECT art FROM tracks t WHERE t.album_id = albums.id AND art IS NOT NULL
                  ORDER BY disc_no, track_no LIMIT 1);",
    )
}
