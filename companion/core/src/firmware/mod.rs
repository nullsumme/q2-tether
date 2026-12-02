//! Installing a firmware on the Q2 (`protocol.md`, Firmware): checking an `update.tar` ([`check`]), the
//! install over the link ([`install`]) and putting it on a card mounted over USB ([`copy_to_card`]).

mod card;
mod install;
mod tar;

use std::path::PathBuf;

use serde::Serialize;

use crate::device::DeviceError;

pub use card::copy_to_card;
pub use install::{Discovery, InstallOptions, InstallReport, Outcome, install};
pub use tar::check;

/// The card path an upload of a firmware takes, and the name on a card's root.
pub const CARD_PATH: &str = "update.tar";
/// Room a firmware needs on the card besides twice its size (stock unpacks it beside itself).
pub const RESERVE: u64 = 64 * 1024 * 1024;
/// Under this battery level (and not charging) the Q2 refuses to install.
pub const MIN_BATTERY: u8 = 16;

/// A checked `update.tar`.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct FirmwareFile {
    pub path: PathBuf,
    pub size: u64,
    pub sha256: String,
    /// The updater identity from `firmware_v20.info`: `V010t`, `V044i`, `V1.36`.
    pub version: String,
    pub flavor: Flavor,
}

impl FirmwareFile {
    /// What the card needs free for it: the size twice and the reserve.
    pub fn room(&self) -> u64 {
        self.size * 2 + RESERVE
    }
}

/// Whose firmware a version looks like.
#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Flavor {
    /// Tether's: `V`, three base-36 digits, then `t` for a release (`V010t` is 0.1.0), `d` for the Development
    /// channel's build of main (`V2XKd`) or `i` for a local dev build (`V044i`).
    /// q2-pod's end in a digit (`V1970`) and older ones in `I`: Other, as they have no Tether link.
    Tether,
    /// Shanling's stock firmware (`V1.36`): no link, so neither the link nor this app work after it.
    Stock,
    /// Neither: someone else's build.
    Other,
}

impl Flavor {
    pub fn of(version: &str) -> Flavor {
        let b = version.as_bytes();
        if b.len() != 5 || b[0] != b'V' {
            return Flavor::Other;
        }
        let base36 = |c: u8| c.is_ascii_digit() || c.is_ascii_uppercase();
        if b[1..4].iter().all(|&c| base36(c)) && matches!(b[4], b't' | b'd' | b'i') {
            return Flavor::Tether;
        }
        if b[1].is_ascii_digit() && b[2] == b'.' && b[3].is_ascii_digit() && b[4].is_ascii_digit() {
            return Flavor::Stock;
        }
        Flavor::Other
    }
}

/// Why a firmware didn't go on the Q2, in words for the user.
#[derive(Debug, thiserror::Error)]
pub enum FirmwareError {
    /// The file isn't a good Q2 update (members, model, MD5s, version).
    #[error("{0}")]
    BadFile(String),
    #[error(
        "{name} doesn't install firmware from this app yet. Update its firmware from its card once to install from here."
    )]
    Unsupported { name: String },
    #[error("The Q2 already runs {version}.")]
    SameVersion { version: String },
    #[error("The Q2's battery is low ({battery}). Put it on the charger, then try again.")]
    BatteryLow { battery: String },
    #[error("The card needs {need} bytes free for this firmware (twice its size and 64 MB).")]
    NoSpace { need: u64 },
    #[error("The Q2's card is missing or in USB mode.")]
    CardMissing,
    #[error("The Q2 refused the firmware: {0}")]
    Refused(String),
    #[error("The Q2 no longer has the uploaded firmware. Try again.")]
    Missing,
    #[error("Nobody confirmed on the Q2 within {minutes} minutes. Try again and press OK on the Q2.")]
    NoAnswer { minutes: u64 },
    #[error(
        "The Q2 hasn't answered for {minutes} minutes. When it has restarted, turn Sync on and look at its firmware here."
    )]
    NotBack { minutes: u64 },
    #[error("cancelled")]
    Cancelled,
    #[error(transparent)]
    Device(#[from] DeviceError),
    #[error(transparent)]
    Io(#[from] std::io::Error),
}

/// What an install or a card copy is doing (`firmware:progress`).
#[derive(Clone, Debug, Serialize, PartialEq)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum FirmwareEvent {
    /// The file checked out; `installed` is the Q2's version, when known.
    Checked {
        version: String,
        size: u64,
        flavor: Flavor,
        installed: Option<String>,
    },
    /// Bytes the Q2 holds.
    Uploading {
        done: u64,
        size: u64,
    },
    /// The Q2 shows its confirmation: waiting for OK.
    Confirm,
    /// The link is gone: the Q2 flashes (a few minutes), then waits for Sync to be turned on.
    Installing,
    /// Bytes written to the mounted card.
    Copying {
        done: u64,
        size: u64,
    },
    Done {
        report: InstallReport,
    },
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn flavors() {
        for v in ["V044i", "V010t", "V0C3t", "VZZZi", "V2XKd"] {
            assert_eq!(Flavor::of(v), Flavor::Tether, "{v}");
        }
        for v in ["V1.36", "V1.34"] {
            assert_eq!(Flavor::of(v), Flavor::Stock, "{v}");
        }
        for v in ["V044", "v044i", "V04xi", "X1.36", "V044ii", "", "V1970", "V1802", "V101I", "V00AI", "V010T", "V2XKD"]
        {
            assert_eq!(Flavor::of(v), Flavor::Other, "{v}");
        }
    }
}
