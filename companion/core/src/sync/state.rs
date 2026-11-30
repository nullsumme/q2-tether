//! What the desktop remembers about each Q2 in the database: its last manifest (`device_files`), which library item
//! each managed path holds (`device_items`), and the journal seq and manifest generation last taken.

use std::collections::{HashMap, HashSet};

use rusqlite::{OptionalExtension, params};
use serde::Serialize;

use super::journal::ItemKind;
use crate::db::{Db, now};
use crate::device::{Kind, Manifest, ManifestFile, Status};
use crate::error::Result;

/// The journal seq last imported from a device.
pub fn journal_seen(db: &Db, device_id: &str) -> Result<u64> {
    let v: Option<i64> = db
        .conn()
        .query_row("SELECT journal_seen FROM device_state WHERE device_id = ?1", [device_id], |r| r.get(0))
        .optional()?;
    Ok(v.unwrap_or(0).max(0) as u64)
}

fn ensure(db: &Db, device_id: &str) -> Result<()> {
    db.conn()
        .execute("INSERT INTO device_state (device_id) VALUES (?1) ON CONFLICT(device_id) DO NOTHING", [device_id])?;
    Ok(())
}

pub fn set_journal_seen(db: &Db, device_id: &str, seq: u64) -> Result<()> {
    ensure(db, device_id)?;
    db.conn().execute(
        "UPDATE device_state SET journal_seen = MAX(journal_seen, ?1) WHERE device_id = ?2",
        params![seq as i64, device_id],
    )?;
    Ok(())
}

/// Saves the last status seen from a device (shown while it is away).
pub fn set_status(db: &Db, device_id: &str, name: &str, status: &Status) -> Result<()> {
    ensure(db, device_id)?;
    db.conn().execute(
        "UPDATE device_state SET name = ?1, status = ?2, seen_at = ?3 WHERE device_id = ?4",
        params![name, serde_json::to_string(status).ok(), now(), device_id],
    )?;
    Ok(())
}

pub fn set_synced(db: &Db, device_id: &str) -> Result<()> {
    ensure(db, device_id)?;
    db.conn().execute("UPDATE device_state SET synced_at = ?1 WHERE device_id = ?2", params![now(), device_id])?;
    Ok(())
}

/// What the desktop last knew of a device.
#[derive(Clone, Debug, Default, Serialize, PartialEq)]
pub struct Remembered {
    pub name: Option<String>,
    pub generation: Option<u64>,
    pub status: Option<Status>,
    pub seen_at: Option<i64>,
    pub synced_at: Option<i64>,
}

pub fn remembered(db: &Db, device_id: &str) -> Result<Remembered> {
    let r = db
        .conn()
        .query_row(
            "SELECT name, generation, status, seen_at, synced_at FROM device_state WHERE device_id = ?1",
            [device_id],
            |r| {
                Ok(Remembered {
                    name: r.get(0)?,
                    generation: r.get::<_, i64>(1).ok().filter(|g| *g >= 0).map(|g| g as u64),
                    status: r.get::<_, Option<String>>(2)?.and_then(|s| serde_json::from_str(&s).ok()),
                    seen_at: r.get(3)?,
                    synced_at: r.get(4)?,
                })
            },
        )
        .optional()?;
    Ok(r.unwrap_or_default())
}

/// Stores a manifest as the device's current one and forgets item links for paths no longer on it.
pub fn store_manifest(db: &Db, m: &Manifest) -> Result<()> {
    ensure(db, &m.device_id)?;
    let mut c = db.conn();
    let tx = c.transaction()?;
    tx.execute("DELETE FROM device_files WHERE device_id = ?1", [&m.device_id])?;
    {
        let mut ins = tx.prepare(
            "INSERT INTO device_files (device_id, path, size, sha256, kind, added) VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
        )?;
        for f in &m.files {
            let kind = serde_json::to_value(f.kind).ok().and_then(|v| v.as_str().map(String::from)).unwrap_or_default();
            ins.execute(params![m.device_id, f.path, f.size as i64, f.sha256, kind, f.added])?;
        }
    }
    tx.execute(
        "DELETE FROM device_items WHERE device_id = ?1 AND path NOT IN (SELECT path FROM device_files WHERE device_id = ?1)",
        [&m.device_id],
    )?;
    tx.execute(
        "UPDATE device_state SET generation = ?1 WHERE device_id = ?2",
        params![m.generation as i64, m.device_id],
    )?;
    tx.commit()?;
    Ok(())
}

/// The manifest as last stored.
pub fn stored_manifest(db: &Db, device_id: &str) -> Result<Option<Manifest>> {
    let known = remembered(db, device_id)?.generation;
    let Some(generation) = known else { return Ok(None) };
    let c = db.conn();
    let mut st =
        c.prepare("SELECT path, size, sha256, kind, added FROM device_files WHERE device_id = ?1 ORDER BY path")?;
    let files = st
        .query_map([device_id], |r| {
            let kind: String = r.get(3)?;
            Ok(ManifestFile {
                path: r.get(0)?,
                size: r.get::<_, i64>(1)? as u64,
                sha256: r.get(2)?,
                kind: serde_json::from_value(serde_json::Value::String(kind)).unwrap_or(Kind::Music),
                added: r.get(4)?,
            })
        })?
        .collect::<rusqlite::Result<_>>()?;
    Ok(Some(Manifest { v: 1, device_id: device_id.into(), generation, files }))
}

/// Records which item a card path holds.
pub fn link_item(db: &Db, device_id: &str, path: &str, kind: ItemKind, id: i64) -> Result<()> {
    db.conn().execute(
        "INSERT INTO device_items (device_id, path, item_kind, item_id) VALUES (?1, ?2, ?3, ?4)
         ON CONFLICT(device_id, path) DO UPDATE SET item_kind = excluded.item_kind, item_id = excluded.item_id",
        params![device_id, path, kind.as_str(), id],
    )?;
    Ok(())
}

pub fn unlink_path(db: &Db, device_id: &str, path: &str) -> Result<()> {
    db.conn().execute("DELETE FROM device_items WHERE device_id = ?1 AND path = ?2", params![device_id, path])?;
    Ok(())
}

/// Card path → item, for the paths in the stored manifest.
pub fn items(db: &Db, device_id: &str) -> Result<HashMap<String, (ItemKind, i64)>> {
    let c = db.conn();
    let mut st = c.prepare(
        "SELECT i.path, i.item_kind, i.item_id FROM device_items i
         JOIN device_files f ON f.device_id = i.device_id AND f.path = i.path WHERE i.device_id = ?1",
    )?;
    let rows =
        st.query_map([device_id], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, i64>(2)?)))?;
    let mut out = HashMap::new();
    for r in rows {
        let (p, k, id) = r?;
        if let Some(k) = ItemKind::parse(&k) {
            out.insert(p, (k, id));
        }
    }
    Ok(out)
}

/// Item id → card path for one kind, as linked so far (including uploads since the manifest was stored).
pub fn linked(db: &Db, device_id: &str, kind: ItemKind) -> Result<HashMap<i64, String>> {
    let c = db.conn();
    let mut st = c.prepare("SELECT item_id, path FROM device_items WHERE device_id = ?1 AND item_kind = ?2")?;
    let rows = st.query_map(params![device_id, kind.as_str()], |r| Ok((r.get(0)?, r.get(1)?)))?;
    Ok(rows.collect::<rusqlite::Result<_>>()?)
}

/// The items on the device now (per the stored manifest).
pub fn on_device(db: &Db, device_id: &str) -> Result<HashSet<(ItemKind, i64)>> {
    Ok(items(db, device_id)?.into_values().collect())
}

/// Remove requests not carried out yet.
pub fn pending_removals(db: &Db, device_id: &str) -> Result<Vec<String>> {
    let c = db.conn();
    let mut st = c.prepare("SELECT path FROM device_requests WHERE device_id = ?1 AND action = 'remove'")?;
    let rows = st.query_map([device_id], |r| r.get(0))?;
    Ok(rows.collect::<rusqlite::Result<_>>()?)
}

/// Drops remove requests whose items are all off the card now.
pub fn settle_requests(db: &Db, device_id: &str) -> Result<()> {
    for path in pending_removals(db, device_id)? {
        if super::journal::items_at(&db.conn(), device_id, &path)?.is_empty() {
            db.conn()
                .execute("DELETE FROM device_requests WHERE device_id = ?1 AND path = ?2", params![device_id, path])?;
        }
    }
    Ok(())
}
