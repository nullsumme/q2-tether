//! The JSON the Q2 and the desktop exchange, as in `docs/protocol.md`. Fields the desktop doesn't need to be
//! present default, so a Q2 that adds fields (allowed within version 1) still parses.

use serde::{Deserialize, Serialize};

/// The protocol version this desktop speaks.
pub const PROTOCOL_VERSION: u32 = 1;

/// `GET /v1/hello`.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Hello {
    pub tether: u32,
    pub device_id: String,
    pub name: String,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub firmware: String,
    #[serde(default)]
    pub paired: bool,
}

/// `GET /v1/status`.
#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct Status {
    /// Percent; `null` when the Q2 can't tell.
    pub battery: Option<u8>,
    pub charging: bool,
    pub card: CardStatus,
    pub playing: bool,
    pub link: LinkStatus,
    pub manifest_generation: u64,
    pub journal_last: u64,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct CardStatus {
    pub present: bool,
    pub total: u64,
    pub free: u64,
    pub managed: u64,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct LinkStatus {
    /// `wifi` (or `usb` some day).
    pub via: String,
    /// Seconds until the link switches itself off.
    pub idle_off_in: Option<u64>,
}

/// What a managed file is.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Music,
    Podcast,
    Playlist,
}

/// `.tether/manifest.json` / `GET /v1/manifest`: every file the desktop placed on the card.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Manifest {
    pub v: u32,
    pub device_id: String,
    pub generation: u64,
    pub files: Vec<ManifestFile>,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct ManifestFile {
    pub path: String,
    pub size: u64,
    pub sha256: String,
    pub kind: Kind,
    /// Unix seconds.
    #[serde(default)]
    pub added: i64,
}

/// One thing that happened on the Q2.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct JournalEvent {
    pub seq: u64,
    /// Unix seconds.
    pub at: i64,
    #[serde(flatten)]
    pub what: Event,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Event {
    /// A track reached its end, or an episode was marked played.
    Played { path: String },
    /// Where an episode or audiobook stopped.
    Position { path: String, seconds: f64 },
    /// A heart turned on or off.
    Favourite { path: String, on: bool },
    /// The Q2 asked for a file (or a folder, ending in `/`) to leave at the next sync.
    RemoveRequest { path: String },
    /// The Q2 asked for a file or folder to stay after all.
    KeepRequest { path: String },
    /// Plays since the last report.
    Plays { path: String, count: u32 },
    /// An event type this desktop doesn't know (newer firmware); ignored.
    #[serde(other)]
    Unknown,
}

/// `GET /v1/journal`.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct JournalPage {
    pub events: Vec<JournalEvent>,
    pub last: u64,
}

/// The answer to a discovery broadcast.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Announcement {
    pub tether: u32,
    pub device_id: String,
    pub name: String,
    pub port: u16,
}
