//! The app's SQLite database: one file holding the library, podcasts and what the desktop knows about each Q2.
//! Migrations are numbered SQL batches run in order; `PRAGMA user_version` records how far a file got.

use std::path::Path;
use std::sync::{Mutex, MutexGuard};

use rusqlite::Connection;

use crate::error::Result;

const MIGRATIONS: &[&str] = &[
    r#"
CREATE TABLE folders (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    added INTEGER NOT NULL
);
CREATE TABLE artists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE albums (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    artist_id INTEGER NOT NULL REFERENCES artists(id),
    year INTEGER,
    art TEXT,
    UNIQUE (title, artist_id)
);
CREATE TABLE tracks (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
    album_id INTEGER NOT NULL REFERENCES albums(id),
    artist_id INTEGER NOT NULL REFERENCES artists(id),
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album_artist TEXT,
    album TEXT NOT NULL,
    track_no INTEGER,
    disc_no INTEGER,
    disc_total INTEGER,
    year INTEGER,
    genre TEXT,
    duration_ms INTEGER,
    format TEXT NOT NULL,
    sample_rate INTEGER,
    bit_depth INTEGER,
    channels INTEGER,
    size INTEGER NOT NULL,
    mtime INTEGER NOT NULL,
    sha256 TEXT,
    sha_key TEXT,
    art TEXT,
    play_count INTEGER NOT NULL DEFAULT 0,
    favourite INTEGER NOT NULL DEFAULT 0,
    last_played INTEGER,
    position REAL
);
CREATE INDEX tracks_album ON tracks(album_id);
CREATE INDEX tracks_artist ON tracks(artist_id);
CREATE INDEX tracks_folder ON tracks(folder_id);
CREATE TABLE playlists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    source TEXT UNIQUE,
    created INTEGER NOT NULL
);
CREATE TABLE playlist_items (
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL,
    track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    PRIMARY KEY (playlist_id, pos)
);
CREATE INDEX playlist_items_track ON playlist_items(track_id);
-- What goes to the Q2: kind 'album' | 'playlist' | 'track'; on_device 0 on a track excludes it from its album.
CREATE TABLE selections (
    kind TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    on_device INTEGER NOT NULL,
    PRIMARY KEY (kind, item_id)
);

CREATE TABLE shows (
    id INTEGER PRIMARY KEY,
    feed_url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    author TEXT,
    description TEXT,
    image_url TEXT,
    link TEXT,
    subscribed INTEGER NOT NULL,
    last_checked INTEGER,
    device_rule TEXT NOT NULL,
    device_n INTEGER NOT NULL,
    played_rule TEXT NOT NULL,
    local_rule TEXT NOT NULL,
    local_days INTEGER NOT NULL
);
CREATE TABLE episodes (
    id INTEGER PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    guid TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    published INTEGER,
    number INTEGER,
    url TEXT NOT NULL,
    mime TEXT,
    length INTEGER,
    duration_s INTEGER,
    local_path TEXT,
    downloaded_at INTEGER,
    size INTEGER,
    sha256 TEXT,
    played INTEGER NOT NULL DEFAULT 0,
    played_at INTEGER,
    position REAL,
    -- 1: kept on the Q2 (keep_request), -1: removed on the Q2 (remove_request), 0: the rules decide.
    pinned INTEGER NOT NULL DEFAULT 0,
    UNIQUE (show_id, guid)
);
CREATE INDEX episodes_show ON episodes(show_id, published);

-- The last manifest seen from each Q2.
CREATE TABLE device_files (
    device_id TEXT NOT NULL,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    kind TEXT NOT NULL,
    added INTEGER NOT NULL,
    PRIMARY KEY (device_id, path)
);
-- Per Q2 (paired or met over USB): the manifest generation and journal seq last taken, its last status.
CREATE TABLE device_state (
    device_id TEXT PRIMARY KEY,
    name TEXT,
    generation INTEGER NOT NULL DEFAULT -1,
    journal_seen INTEGER NOT NULL DEFAULT 0,
    status TEXT,
    seen_at INTEGER,
    synced_at INTEGER
);
-- Which library item a card path holds ('track' | 'episode' | 'playlist'), recorded when the desktop places it.
CREATE TABLE device_items (
    device_id TEXT NOT NULL,
    path TEXT NOT NULL,
    item_kind TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    PRIMARY KEY (device_id, path)
);
-- The Q2's remove/keep requests not yet carried out by a sync.
-- detail: the selections a remove request switched off (JSON), so a keep request can switch them on again.
CREATE TABLE device_requests (
    device_id TEXT NOT NULL,
    path TEXT NOT NULL,
    action TEXT NOT NULL,
    at INTEGER NOT NULL,
    detail TEXT,
    PRIMARY KEY (device_id, path)
);
-- "From Pocket": the journal events imported, for the device page.
CREATE TABLE device_log (
    id INTEGER PRIMARY KEY,
    device_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    at INTEGER NOT NULL,
    event TEXT NOT NULL,
    path TEXT NOT NULL,
    detail TEXT,
    title TEXT
);
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"#,
    r#"
-- Journal events two takes imported at once (before take_journal ran one import at a time) are logged twice.
DELETE FROM device_log WHERE id NOT IN (SELECT MIN(id) FROM device_log GROUP BY device_id, seq, at, event, path);
"#,
];

/// The database, behind a mutex: calls are short, and the scanner batches its writes in transactions.
pub struct Db {
    conn: Mutex<Connection>,
}

impl Db {
    pub fn open(path: impl AsRef<Path>) -> Result<Db> {
        if let Some(dir) = path.as_ref().parent() {
            std::fs::create_dir_all(dir)?;
        }
        Self::init(Connection::open(path)?)
    }

    pub fn open_in_memory() -> Result<Db> {
        Self::init(Connection::open_in_memory()?)
    }

    fn init(mut conn: Connection) -> Result<Db> {
        conn.execute_batch("PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL; PRAGMA synchronous = NORMAL;")?;
        let have: i64 = conn.query_row("PRAGMA user_version", [], |r| r.get(0))?;
        for (i, sql) in MIGRATIONS.iter().enumerate().skip(have as usize) {
            let tx = conn.transaction()?;
            tx.execute_batch(sql)?;
            tx.pragma_update(None, "user_version", i as i64 + 1)?;
            tx.commit()?;
        }
        Ok(Db { conn: Mutex::new(conn) })
    }

    /// The connection, for one short piece of work.
    pub fn conn(&self) -> MutexGuard<'_, Connection> {
        self.conn.lock().unwrap_or_else(|e| e.into_inner())
    }

    /// A setting's value (JSON), if set.
    pub fn setting<T: serde::de::DeserializeOwned>(&self, key: &str) -> Result<Option<T>> {
        use rusqlite::OptionalExtension;
        let v: Option<String> =
            self.conn().query_row("SELECT value FROM settings WHERE key = ?1", [key], |r| r.get(0)).optional()?;
        Ok(v.and_then(|v| serde_json::from_str(&v).ok()))
    }

    pub fn set_setting<T: serde::Serialize>(&self, key: &str, value: &T) -> Result<()> {
        let v = serde_json::to_string(value).map_err(|e| crate::Error::Invalid(e.to_string()))?;
        self.conn().execute(
            "INSERT INTO settings (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [key, &v],
        )?;
        Ok(())
    }
}

/// Unix seconds now.
pub fn now() -> i64 {
    chrono::Utc::now().timestamp()
}
