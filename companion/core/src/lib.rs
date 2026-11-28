//! Tether Companion's core, with no UI code: the Q2 link ([`device`]), the music library ([`library`]),
//! podcasts ([`podcasts`]), the sync planner and executor ([`sync`]), the desktop player ([`player`]) and firmware
//! installs ([`firmware`]).
//!
//! Everything persistent lives in one SQLite database ([`db::Db`]), plus `devices.json` (pairing secrets, see
//! [`device::DeviceStore`]) and the art cache and podcast downloads in the app's folders.

pub mod db;
pub mod device;
mod error;
pub mod firmware;
mod fsutil;
pub mod library;
pub mod player;
pub mod podcasts;
pub mod sync;

pub use error::{Error, Result};
pub use fsutil::{sha256_file, write_atomic};
