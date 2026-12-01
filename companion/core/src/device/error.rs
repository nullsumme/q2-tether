//! Errors from talking to a Q2: one [`ErrorCode`] per code in the protocol, plus what can go wrong on the way.

use std::fmt;

use serde::Serialize;

/// The `error` codes of the protocol's error bodies.
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    BadRequest,
    BadPath,
    BadRange,
    Unpaired,
    BadSignature,
    Stale,
    BadCode,
    NotManaged,
    NotFound,
    Conflict,
    Busy,
    TooLarge,
    HashMismatch,
    PairingLocked,
    NoSpace,
    CardMissing,
    ShuttingDown,
    BadFirmware,
    SameVersion,
    BatteryLow,
    /// A code this desktop doesn't know.
    Other(String),
}

impl ErrorCode {
    pub fn parse(s: &str) -> ErrorCode {
        use ErrorCode::*;
        match s {
            "bad_request" => BadRequest,
            "bad_path" => BadPath,
            "bad_range" => BadRange,
            "unpaired" => Unpaired,
            "bad_signature" => BadSignature,
            "stale" => Stale,
            "bad_code" => BadCode,
            "not_managed" => NotManaged,
            "not_found" => NotFound,
            "conflict" => Conflict,
            "busy" => Busy,
            "too_large" => TooLarge,
            "hash_mismatch" => HashMismatch,
            "pairing_locked" => PairingLocked,
            "no_space" => NoSpace,
            "card_missing" => CardMissing,
            "shutting_down" => ShuttingDown,
            "bad_firmware" => BadFirmware,
            "same_version" => SameVersion,
            "battery_low" => BatteryLow,
            other => Other(other.to_string()),
        }
    }

    pub fn as_str(&self) -> &str {
        use ErrorCode::*;
        match self {
            BadRequest => "bad_request",
            BadPath => "bad_path",
            BadRange => "bad_range",
            Unpaired => "unpaired",
            BadSignature => "bad_signature",
            Stale => "stale",
            BadCode => "bad_code",
            NotManaged => "not_managed",
            NotFound => "not_found",
            Conflict => "conflict",
            Busy => "busy",
            TooLarge => "too_large",
            HashMismatch => "hash_mismatch",
            PairingLocked => "pairing_locked",
            NoSpace => "no_space",
            CardMissing => "card_missing",
            ShuttingDown => "shutting_down",
            BadFirmware => "bad_firmware",
            SameVersion => "same_version",
            BatteryLow => "battery_low",
            Other(s) => s,
        }
    }
}

impl fmt::Display for ErrorCode {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

#[derive(Debug, thiserror::Error)]
pub enum DeviceError {
    /// The Q2 answered with an error body.
    #[error("the Q2 refused: {code} ({message}, HTTP {status})")]
    Remote {
        status: u16,
        code: ErrorCode,
        message: String,
        /// `bad_range`: the part's length.
        offset: Option<u64>,
        /// `stale`: the last seq the Q2 accepted.
        seq: Option<u64>,
        /// `busy`: the `Retry-After` header, seconds.
        retry_after: Option<u64>,
    },
    #[error("can't reach the Q2: {}", transport_text(.0))]
    Transport(#[from] reqwest::Error),
    #[error("unexpected answer from the Q2: {0}")]
    Protocol(String),
    #[error("the Q2 speaks link version {device}; update Tether Companion")]
    DesktopTooOld { device: u32 },
    #[error("the Q2 speaks link version {device}; update the Q2's firmware")]
    FirmwareTooOld { device: u32 },
    #[error("no paired Q2 with id {0}")]
    NotPaired(String),
    #[error("cancelled")]
    Cancelled,
    #[error("empty files can't be uploaded: {0}")]
    EmptyFile(String),
    #[error(transparent)]
    Io(#[from] std::io::Error),
}

impl DeviceError {
    /// The protocol error code, when the Q2 answered with one.
    pub fn code(&self) -> Option<&ErrorCode> {
        match self {
            DeviceError::Remote { code, .. } => Some(code),
            _ => None,
        }
    }

    /// Worth trying again: the connection broke or timed out.
    pub fn is_transient(&self) -> bool {
        matches!(self, DeviceError::Transport(_))
    }
}

pub type Result<T, E = DeviceError> = std::result::Result<T, E>;

/// A transport error in words a person can act on.
fn transport_text(e: &reqwest::Error) -> &'static str {
    if e.is_builder() {
        "that isn't an address (try 192.168.1.42 or pocket.local)"
    } else if e.is_timeout() {
        "it didn't answer in time"
    } else if e.is_connect() {
        "nothing answers there: is Sync on on the Q2, and is it on this Wi-Fi?"
    } else {
        "the connection broke off: is Sync still on on the Q2?"
    }
}
