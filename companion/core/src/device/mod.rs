//! The link to a Q2 (`docs/protocol.md`): discovery, pairing, signed calls, resumable uploads, the journal.
//!
//! Open calls are free functions ([`hello`], [`pair_start`], [`pair_finish`]); everything after pairing goes through
//! a [`DeviceClient`], which takes its token and seq from the [`DeviceStore`].

mod client;
mod discovery;
mod error;
mod sign;
mod store;
mod types;

pub use client::{
    CHUNK, DEFAULT_PORT, DeviceClient, PendingPairing, UploadRequest, Uploaded, encode_query, hello, normalize_host,
    pair_finish, pair_start,
};
pub use discovery::{DISCOVERY_PORT, Found, discover, discover_at};
pub use error::{DeviceError, ErrorCode, Result};
pub use sign::{sha256_hex, signature};
pub use store::{DeviceStore, PairedDevice};
pub use types::*;
