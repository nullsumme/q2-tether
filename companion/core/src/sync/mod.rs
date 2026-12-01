//! Syncing the Q2: the [`plan`] (desired set against the manifest), [`paths`] on the card, the [`execute`] step
//! over a [`Target`] (Wi-Fi or USB), [`journal`] import, and the per-device [`state`] kept in the database.

pub mod execute;
pub mod journal;
pub mod paths;
pub mod plan;
pub mod state;
pub mod target;

pub use execute::{
    Context, Needed, SyncEvent, SyncOptions, SyncReport, execute, prepare, sync, sync_needed, take_journal,
};
pub use journal::{ItemKind, JournalImport, LogEntry};
pub use plan::{Plan, PlanAdd, PlanOptions, PlanRemove, Source, plan};
pub use target::{Target, UsbCard, UsbTarget, WifiTarget, find_usb_cards};
