//! M3U/M3U8 import: entries are matched to library tracks by path (relative entries against the playlist's
//! folder, `file://` URLs decoded, Windows separators accepted). Streams and unknown files are reported back.

use std::path::{Path, PathBuf};

use rusqlite::{OptionalExtension, params};

use super::{Library, set_items};
use crate::db::now;
use crate::error::Result;

fn entry_path(base: &Path, line: &str) -> Option<PathBuf> {
    let line = line.trim().trim_start_matches('\u{feff}');
    if line.is_empty() || line.starts_with('#') {
        return None;
    }
    if let Some(rest) = line.strip_prefix("file://") {
        let decoded = percent_encoding::percent_decode_str(rest).decode_utf8_lossy().into_owned();
        return Some(PathBuf::from(decoded));
    }
    if line.contains("://") {
        return None;
    }
    let p = PathBuf::from(line.replace('\\', "/"));
    Some(if p.is_absolute() { p } else { base.join(p) })
}

pub(super) fn import(lib: &Library, path: &Path) -> Result<(i64, Vec<String>)> {
    let path = std::fs::canonicalize(path)?;
    let text = String::from_utf8_lossy(&std::fs::read(&path)?).into_owned();
    let base = path.parent().unwrap_or(Path::new("/"));
    let mut ids = vec![];
    let mut missing = vec![];
    for line in text.lines() {
        let Some(p) = entry_path(base, line) else {
            if line.contains("://") && !line.trim_start().starts_with('#') {
                missing.push(line.trim().to_string());
            }
            continue;
        };
        let p = std::fs::canonicalize(&p).unwrap_or(p);
        match lib.track_by_path(&p.to_string_lossy())? {
            Some(id) => ids.push(id),
            None => missing.push(line.trim().to_string()),
        }
    }
    let name = path.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_else(|| "Playlist".into());
    let source = path.to_string_lossy().into_owned();
    let mut c = lib.db.conn();
    let tx = c.transaction()?;
    let existing: Option<i64> =
        tx.query_row("SELECT id FROM playlists WHERE source = ?1", [&source], |r| r.get(0)).optional()?;
    let id = match existing {
        Some(id) => id,
        None => {
            tx.execute(
                "INSERT INTO playlists (name, source, created) VALUES (?1, ?2, ?3)",
                params![name, source, now()],
            )?;
            tx.last_insert_rowid()
        }
    };
    set_items(&tx, id, &ids)?;
    tx.commit()?;
    Ok((id, missing))
}
