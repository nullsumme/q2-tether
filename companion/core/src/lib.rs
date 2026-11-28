//! Tether Companion's core, with no UI code: the Q2 link ([`device`]), the music library ([`library`]),
//! podcasts ([`podcasts`]), the sync planner and executor ([`sync`]) and the desktop player ([`player`], a stub).
//!
//! Everything persistent lives in one SQLite database ([`db::Db`]) and a few JSON files in the app's data folder.

pub mod device;
mod fsutil;

pub use fsutil::{sha256_file, write_atomic};
