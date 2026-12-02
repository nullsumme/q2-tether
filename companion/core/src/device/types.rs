//! The JSON the Q2 and the desktop exchange, as in `protocol.md`. Fields the desktop doesn't need to be
//! present default, so a Q2 that adds fields (allowed within version 1) still parses.

use serde::{Deserialize, Serialize};

/// The newest protocol version this desktop speaks (protocol.md, Versioning: hello's `tether`).
pub const PROTOCOL_VERSION: u32 = 1;
/// The oldest one it still speaks: a Q2 between the two works; the app understands a range, the firmware one number.
pub const PROTOCOL_OLDEST: u32 = 1;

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
    /// The installed firmware's updater identity (`V044i`, `V1.36`); missing on an older Q2.
    #[serde(default)]
    pub version: Option<String>,
    /// Optional calls this Q2 has (`firmware`).
    #[serde(default)]
    pub features: Vec<String>,
    #[serde(default)]
    pub paired: bool,
}

impl Hello {
    /// Whether the Q2 offers an optional call (`features`).
    pub fn has(&self, feature: &str) -> bool {
        self.features.iter().any(|f| f == feature)
    }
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

/// What a managed file is (`firmware`: an upload of `update.tar`, never in the manifest).
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Music,
    Podcast,
    Playlist,
    Firmware,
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

/// `GET /v1/firmware`.
#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct FirmwareState {
    /// The installed firmware's version (as in `hello`).
    pub version: Option<String>,
    /// The card's `update.tar` as the last upload or install call found it.
    pub card: Option<CardFirmware>,
    pub install: InstallState,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct CardFirmware {
    pub size: u64,
    pub sha256: String,
    pub version: Option<String>,
}

/// Where a firmware install stands on the Q2.
#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum InstallState {
    #[default]
    None,
    /// The Q2 shows stock's confirmation.
    Asked,
    /// The user said Cancel, or the Q2's own checks refused (its battery).
    Declined,
    /// A state this desktop doesn't know.
    #[serde(other)]
    Unknown,
}
