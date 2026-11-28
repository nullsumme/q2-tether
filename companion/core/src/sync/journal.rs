//! Taking the Q2's journal into the library: plays, positions, favourites and play counts land on tracks and
//! episodes; remove and keep requests change what is selected (and are remembered until a sync carries them out,
//! so the plan can say why something leaves). Every event is logged for the device page's "From Pocket" list.

use std::collections::{BTreeSet, HashMap};

use rusqlite::{Connection, OptionalExtension, params};
use serde::{Deserialize, Serialize};

use crate::db::Db;
use crate::device::{Event, JournalEvent};
use crate::error::Result;
use crate::library::{Item, Library};
use crate::podcasts::Podcasts;

/// What a card path holds, per `device_items`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ItemKind {
    Track,
    Episode,
    Playlist,
}

impl ItemKind {
    pub fn as_str(self) -> &'static str {
        match self {
            ItemKind::Track => "track",
            ItemKind::Episode => "episode",
            ItemKind::Playlist => "playlist",
        }
    }

    pub fn parse(s: &str) -> Option<ItemKind> {
        match s {
            "track" => Some(ItemKind::Track),
            "episode" => Some(ItemKind::Episode),
            "playlist" => Some(ItemKind::Playlist),
            _ => None,
        }
    }
}

/// The items at `path`, or under it when it is a folder (ends with `/`).
pub(crate) fn items_at(c: &Connection, device_id: &str, path: &str) -> rusqlite::Result<Vec<(String, ItemKind, i64)>> {
    let (sql, arg) = if path.ends_with('/') {
        (
            "SELECT path, item_kind, item_id FROM device_items WHERE device_id = ?1 AND substr(path, 1, length(?2)) = ?2",
            path.to_string(),
        )
    } else {
        ("SELECT path, item_kind, item_id FROM device_items WHERE device_id = ?1 AND path = ?2", path.to_string())
    };
    let mut st = c.prepare(sql)?;
    let rows = st.query_map(params![device_id, arg], |r| {
        Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, i64>(2)?))
    })?;
    let mut out = vec![];
    for r in rows {
        let (p, k, id) = r?;
        if let Some(k) = ItemKind::parse(&k) {
            out.push((p, k, id));
        }
    }
    Ok(out)
}

/// A switch a remove request turned off, to turn back on for a keep request.
#[derive(Serialize, Deserialize)]
struct Undo {
    items: Vec<Item>,
    episodes: Vec<i64>,
}

/// What an import did.
#[derive(Clone, Debug, Default, Serialize, PartialEq, Eq)]
pub struct JournalImport {
    pub events: usize,
    /// The highest seq taken (ack up to this).
    pub last: u64,
    pub remove_requests: usize,
    pub keep_requests: usize,
}

/// Takes `events` (oldest first) into the library for `device_id`.
pub fn import(
    lib: &Library,
    pods: &Podcasts,
    db: &Db,
    device_id: &str,
    events: &[JournalEvent],
) -> Result<JournalImport> {
    let mut out = JournalImport { events: events.len(), ..Default::default() };
    for ev in events {
        out.last = out.last.max(ev.seq);
        let (kind, path, detail) = match &ev.what {
            Event::Played { path } => ("played", path, None),
            Event::Position { path, seconds } => ("position", path, Some(seconds.to_string())),
            Event::Favourite { path, on } => ("favourite", path, Some(on.to_string())),
            Event::RemoveRequest { path } => ("remove_request", path, None),
            Event::KeepRequest { path } => ("keep_request", path, None),
            Event::Plays { path, count } => ("plays", path, Some(count.to_string())),
            Event::Unknown => continue,
        };
        let items = items_at(&db.conn(), device_id, path)?;
        match &ev.what {
            Event::Played { .. } => {
                for &(_, k, id) in &items {
                    match k {
                        ItemKind::Episode => pods.set_played(id, true)?,
                        ItemKind::Track => {
                            db.conn()
                                .execute("UPDATE tracks SET last_played = ?1 WHERE id = ?2", params![ev.at, id])?;
                        }
                        ItemKind::Playlist => {}
                    }
                }
            }
            Event::Position { seconds, .. } => {
                for &(_, k, id) in &items {
                    match k {
                        ItemKind::Episode => pods.set_position(id, *seconds)?,
                        ItemKind::Track => {
                            db.conn().execute("UPDATE tracks SET position = ?1 WHERE id = ?2", params![seconds, id])?;
                        }
                        ItemKind::Playlist => {}
                    }
                }
            }
            Event::Favourite { on, .. } => {
                for &(_, k, id) in &items {
                    if k == ItemKind::Track {
                        db.conn().execute("UPDATE tracks SET favourite = ?1 WHERE id = ?2", params![on, id])?;
                    }
                }
            }
            Event::Plays { count, .. } => {
                for &(_, k, id) in &items {
                    if k == ItemKind::Track {
                        db.conn().execute(
                            "UPDATE tracks SET play_count = play_count + ?1, last_played = MAX(COALESCE(last_played, 0), ?2)
                             WHERE id = ?3",
                            params![count, ev.at, id],
                        )?;
                    }
                }
            }
            Event::RemoveRequest { path } => {
                out.remove_requests += 1;
                let undo = switch_off(lib, pods, db, &items)?;
                let detail = serde_json::to_string(&undo).ok();
                db.conn().execute(
                    "INSERT INTO device_requests (device_id, path, action, at, detail) VALUES (?1, ?2, 'remove', ?3, ?4)
                     ON CONFLICT(device_id, path) DO UPDATE SET action = 'remove', at = excluded.at, detail = excluded.detail",
                    params![device_id, path, ev.at, detail],
                )?;
            }
            Event::KeepRequest { path } => {
                out.keep_requests += 1;
                let pending: Option<Option<String>> = db
                    .conn()
                    .query_row(
                        "SELECT detail FROM device_requests WHERE device_id = ?1 AND path = ?2 AND action = 'remove'",
                        params![device_id, path],
                        |r| r.get(0),
                    )
                    .optional()?;
                match pending {
                    Some(detail) => {
                        if let Some(undo) = detail.and_then(|d| serde_json::from_str::<Undo>(&d).ok()) {
                            for item in undo.items {
                                lib.set_on_device(item, true)?;
                            }
                            for e in undo.episodes {
                                pods.set_pinned(e, 0)?;
                            }
                        }
                        db.conn().execute(
                            "DELETE FROM device_requests WHERE device_id = ?1 AND path = ?2",
                            params![device_id, path],
                        )?;
                    }
                    None => {
                        for &(_, k, id) in &items {
                            if k == ItemKind::Episode {
                                pods.set_pinned(id, 1)?;
                            }
                        }
                    }
                }
            }
            Event::Unknown => {}
        }
        let title = describe(db, &items)?;
        db.conn().execute(
            "INSERT INTO device_log (device_id, seq, at, event, path, detail, title) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
            params![device_id, ev.seq as i64, ev.at, kind, path, detail, title],
        )?;
    }
    Ok(out)
}

/// Turns off what a remove request names: whole albums when every wanted track of an album is under the path,
/// else single tracks; episodes are pinned off; playlists switched off.
fn switch_off(lib: &Library, pods: &Podcasts, db: &Db, items: &[(String, ItemKind, i64)]) -> Result<Undo> {
    let mut undo = Undo { items: vec![], episodes: vec![] };
    let tracks: BTreeSet<i64> = items.iter().filter(|i| i.1 == ItemKind::Track).map(|i| i.2).collect();
    let mut by_album: HashMap<i64, Vec<i64>> = HashMap::new();
    for t in &tracks {
        if let Ok(track) = lib.track(*t) {
            by_album.entry(track.album_id).or_default().push(*t);
        }
    }
    for (album, ids) in by_album {
        let a = lib.album(album)?;
        let wanted: Vec<i64> = lib
            .tracks(&crate::library::TrackFilter { album_id: Some(album), ..Default::default() })?
            .into_iter()
            .filter(|t| t.wanted)
            .map(|t| t.id)
            .collect();
        let album_on: bool = db.conn().query_row(
            "SELECT EXISTS (SELECT 1 FROM selections WHERE kind = 'album' AND item_id = ?1 AND on_device = 1)",
            [album],
            |r| r.get(0),
        )?;
        if album_on && wanted.iter().all(|w| ids.contains(w)) {
            lib.set_on_device(Item::Album(a.id), false)?;
            undo.items.push(Item::Album(a.id));
        } else {
            for id in ids.into_iter().filter(|id| wanted.contains(id)) {
                lib.set_on_device(Item::Track(id), false)?;
                undo.items.push(Item::Track(id));
            }
        }
    }
    for &(_, k, id) in items {
        match k {
            ItemKind::Episode => {
                pods.set_pinned(id, -1)?;
                undo.episodes.push(id);
            }
            ItemKind::Playlist => {
                lib.set_on_device(Item::Playlist(id), false)?;
                undo.items.push(Item::Playlist(id));
            }
            ItemKind::Track => {}
        }
    }
    Ok(undo)
}

/// A short title for a log line: the track, episode or playlist, or the album for a folder.
fn describe(db: &Db, items: &[(String, ItemKind, i64)]) -> Result<Option<String>> {
    let Some(&(_, kind, id)) = items.first() else { return Ok(None) };
    let c = db.conn();
    let one = items.len() == 1;
    let sql = match (kind, one) {
        (ItemKind::Track, true) => "SELECT artist || ' – ' || title FROM tracks WHERE id = ?1",
        (ItemKind::Track, false) => "SELECT COALESCE(album_artist, artist) || ' – ' || album FROM tracks WHERE id = ?1",
        (ItemKind::Episode, _) => {
            "SELECT s.title || ' – ' || e.title FROM episodes e JOIN shows s ON s.id = e.show_id WHERE e.id = ?1"
        }
        (ItemKind::Playlist, _) => "SELECT name FROM playlists WHERE id = ?1",
    };
    Ok(c.query_row(sql, [id], |r| r.get(0)).optional()?)
}

/// A "From Pocket" line.
#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct LogEntry {
    pub seq: i64,
    pub at: i64,
    /// `played`, `position`, `favourite`, `remove_request`, `keep_request`, `plays`.
    pub event: String,
    pub path: String,
    pub detail: Option<String>,
    pub title: Option<String>,
}

/// The latest imported journal events for a device, newest first.
pub fn log(db: &Db, device_id: &str, limit: i64) -> Result<Vec<LogEntry>> {
    let c = db.conn();
    let mut st = c.prepare(
        "SELECT seq, at, event, path, detail, title FROM device_log WHERE device_id = ?1 ORDER BY seq DESC LIMIT ?2",
    )?;
    let rows = st.query_map(params![device_id, limit], |r| {
        Ok(LogEntry {
            seq: r.get(0)?,
            at: r.get(1)?,
            event: r.get(2)?,
            path: r.get(3)?,
            detail: r.get(4)?,
            title: r.get(5)?,
        })
    })?;
    Ok(rows.collect::<rusqlite::Result<_>>()?)
}
