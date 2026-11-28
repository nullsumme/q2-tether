//! The desktop player (not built yet): plays library tracks and podcast episodes on this computer.
//!
//! The intended implementation decodes with symphonia and outputs with cpal on its own thread, driven by
//! [`PlayerCommand`]s, reporting [`PlayerEvent`]s; positions and plays go into the same database fields the Q2's
//! journal fills (play counts, last played, episode positions). Files are played as they are, never converted.
//! Every method here answers [`Error::Invalid`] until then.

use serde::{Deserialize, Serialize};

use crate::error::{Error, Result};

/// What can be played.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", content = "id", rename_all = "snake_case")]
pub enum Playable {
    Track(i64),
    Episode(i64),
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum PlayerCommand {
    /// Replaces the queue and starts at `start`.
    Play {
        queue: Vec<Playable>,
        start: usize,
    },
    Pause,
    Resume,
    Next,
    Previous,
    Seek {
        seconds: f64,
    },
    /// 0.0 to 1.0.
    Volume {
        level: f32,
    },
    Stop,
}

#[derive(Clone, Debug, Serialize, PartialEq)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum PlayerEvent {
    NowPlaying { item: Playable, index: usize, duration: Option<f64> },
    Position { seconds: f64 },
    Paused,
    Stopped,
    Error { message: String },
}

/// The player's state for the UI.
#[derive(Clone, Debug, Default, Serialize, PartialEq)]
pub struct PlayerState {
    pub queue: Vec<Playable>,
    pub index: Option<usize>,
    pub playing: bool,
    pub position: f64,
    pub volume: f32,
}

/// The player.
#[derive(Default)]
pub struct Player {
    state: PlayerState,
}

impl Player {
    pub fn new() -> Player {
        Player::default()
    }

    pub fn state(&self) -> &PlayerState {
        &self.state
    }

    /// Carries out a command (not implemented yet).
    pub fn send(&mut self, _command: PlayerCommand) -> Result<()> {
        Err(Error::Invalid("the desktop player is not built yet".into()))
    }
}
