//! The desktop player: plays library tracks and podcast episodes on this computer, downloaded or streamed
//! ([`stream`]).
//!
//! Files are decoded with symphonia ([`decode`]) and played as they are, never converted on disk. One output
//! stream (cpal, on its own thread: [`output`]) stays open while tracks change and is fed from a buffer the engine
//! keeps two seconds ahead, decoding the next track before the current one ends: tracks of an album follow each
//! other without a gap. The stream runs at the device's own rate; files at other rates are resampled
//! ([`resample`]), so a queue mixing 44.1, 48 and 96 kHz files plays through one stream.
//!
//! The engine runs on a thread of its own, driven by [`Player`]'s methods, and reports [`PlayerState`] on every
//! change and about four times a second while playing. Plays go into the same database fields the Q2's journal
//! fills: a track counts once it has played half its length (or four minutes), episodes are marked played at their
//! end and remember where they were stopped.

pub mod decode;
mod engine;
pub mod output;
mod queue;
pub mod resample;
pub mod stream;

use std::sync::mpsc::{self, Sender};
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;

use serde::{Deserialize, Serialize};

use crate::error::{Error, Result};
use crate::library::{Library, TrackFilter};
use crate::podcasts::Podcasts;
pub use output::{AudioBackend, AudioOutput, CpalBackend, NullBackend, OutputDevice, OutputInfo, Shared};
pub use queue::{Queue, RESTART_AFTER, Repeat};

/// What can be played.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(tag = "kind", content = "id", rename_all = "snake_case")]
pub enum Playable {
    Track(i64),
    Episode(i64),
}

#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    #[default]
    Stopped,
    Playing,
    Paused,
}

/// A queue entry, for showing.
#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct QueueEntry {
    pub item: Playable,
    pub title: String,
    /// The artist, or the show of an episode.
    pub artist: String,
    pub album: Option<String>,
    /// A file path (tracks only).
    pub art: Option<String>,
    /// Seconds, from the library.
    pub duration: Option<f64>,
    /// The file's extension (`flac`, `m4a`, ...).
    pub format: String,
}

/// What is playing, with the file's own format as decoded.
#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct NowPlaying {
    #[serde(flatten)]
    pub entry: QueueEntry,
    pub sample_rate: Option<u32>,
    pub channels: Option<u16>,
}

/// The queue in play order (shuffled when shuffling); `index` is the current entry.
#[derive(Clone, Debug, Default, Serialize, PartialEq)]
pub struct QueueView {
    pub entries: Vec<QueueEntry>,
    pub index: Option<usize>,
}

/// The player's state for the UI.
#[derive(Clone, Debug, Default, Serialize, PartialEq)]
pub struct PlayerState {
    pub status: Status,
    /// The current entry's place in the queue (play order).
    pub index: Option<usize>,
    pub now: Option<NowPlaying>,
    /// Seconds into the current entry.
    pub position: f64,
    pub duration: Option<f64>,
    /// 0 to 1.
    pub volume: f32,
    pub shuffle: bool,
    pub repeat: Repeat,
    pub queue_len: usize,
    /// Changes whenever the queue or its order does (refetch it then).
    pub queue_version: u64,
    /// The chosen output device; `None` follows the system default.
    pub device: Option<String>,
    /// The open stream.
    pub output: Option<OutputInfo>,
    /// The last problem (a file that won't play, a device that went away), until the next play.
    pub error: Option<String>,
}

/// Remembered between runs (the `player` setting).
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct PlayerSettings {
    pub volume: f32,
    pub shuffle: bool,
    pub repeat: Repeat,
    pub device: Option<String>,
}

impl Default for PlayerSettings {
    fn default() -> Self {
        PlayerSettings { volume: 0.8, shuffle: false, repeat: Repeat::Off, device: None }
    }
}

/// Diagnostics.
#[derive(Clone, Copy, Debug, Default, Serialize, PartialEq, Eq)]
pub struct PlayerStats {
    /// Times the output ran dry while audio was due.
    pub underruns: u64,
}

pub(crate) enum Cmd {
    Play { queue: Vec<Playable>, start: Option<usize> },
    Toggle,
    Pause,
    Resume,
    Stop,
    Next,
    Previous,
    Seek(f64),
    Volume(f32),
    Shuffle(bool),
    Repeat(Repeat),
    Jump(usize),
    Device(Option<String>),
    Queue(Sender<QueueView>),
    Quit,
}

/// The player. Methods return at once; the engine thread carries them out and reports through the state callback.
pub struct Player {
    tx: Sender<Cmd>,
    state: Arc<Mutex<PlayerState>>,
    backend: Arc<dyn AudioBackend>,
    shared: Arc<Shared>,
    lib: Library,
    thread: Option<JoinHandle<()>>,
}

impl Player {
    /// A player on the computer's sound output.
    pub fn new(lib: Library, pods: Podcasts, on_state: impl Fn(&PlayerState) + Send + 'static) -> Player {
        Self::with_backend(lib, pods, Arc::new(CpalBackend), on_state)
    }

    /// A player on another output (tests use [`NullBackend`]).
    pub fn with_backend(
        lib: Library,
        pods: Podcasts,
        backend: Arc<dyn AudioBackend>,
        on_state: impl Fn(&PlayerState) + Send + 'static,
    ) -> Player {
        let (tx, rx) = mpsc::channel();
        let state = Arc::new(Mutex::new(PlayerState::default()));
        let shared = Arc::new(Shared::default());
        let engine = engine::Engine::new(
            rx,
            lib.clone(),
            pods,
            backend.clone(),
            shared.clone(),
            state.clone(),
            Box::new(on_state),
        );
        let thread = std::thread::Builder::new()
            .name("tether-player".into())
            .spawn(move || engine.run())
            .expect("start the player thread");
        Player { tx, state, backend, shared, lib, thread: Some(thread) }
    }

    fn send(&self, c: Cmd) -> Result<()> {
        self.tx.send(c).map_err(|_| Error::Audio("the player stopped".into()))
    }

    /// Replaces the queue and plays from `start` (an index into `queue`; without one the first, or a random one
    /// when shuffling).
    pub fn play(&self, queue: Vec<Playable>, start: Option<usize>) -> Result<()> {
        self.send(Cmd::Play { queue, start })
    }

    /// Plays an album in track order, from its `start`th track.
    pub fn play_album(&self, album_id: i64, start: Option<usize>) -> Result<()> {
        let tracks = self.lib.tracks(&TrackFilter { album_id: Some(album_id), ..Default::default() })?;
        if tracks.is_empty() {
            return Err(Error::NotFound(format!("album {album_id}")));
        }
        self.play(tracks.into_iter().map(|t| Playable::Track(t.id)).collect(), start)
    }

    /// Plays a playlist in its order, from its `start`th track.
    pub fn play_playlist(&self, playlist_id: i64, start: Option<usize>) -> Result<()> {
        let tracks = self.lib.tracks(&TrackFilter { playlist_id: Some(playlist_id), ..Default::default() })?;
        if tracks.is_empty() {
            return Err(Error::Invalid("the playlist is empty".into()));
        }
        self.play(tracks.into_iter().map(|t| Playable::Track(t.id)).collect(), start)
    }

    pub fn play_tracks(&self, track_ids: &[i64], start: Option<usize>) -> Result<()> {
        self.play(track_ids.iter().map(|id| Playable::Track(*id)).collect(), start)
    }

    /// Plays or pauses; stopped, it starts the queue's current entry.
    pub fn toggle(&self) -> Result<()> {
        self.send(Cmd::Toggle)
    }

    pub fn pause(&self) -> Result<()> {
        self.send(Cmd::Pause)
    }

    pub fn resume(&self) -> Result<()> {
        self.send(Cmd::Resume)
    }

    pub fn stop(&self) -> Result<()> {
        self.send(Cmd::Stop)
    }

    pub fn next(&self) -> Result<()> {
        self.send(Cmd::Next)
    }

    /// The previous entry, or the start of this one after [`RESTART_AFTER`] seconds.
    pub fn previous(&self) -> Result<()> {
        self.send(Cmd::Previous)
    }

    pub fn seek(&self, seconds: f64) -> Result<()> {
        self.send(Cmd::Seek(seconds))
    }

    /// 0 to 1.
    pub fn set_volume(&self, level: f32) -> Result<()> {
        self.send(Cmd::Volume(level))
    }

    pub fn set_shuffle(&self, on: bool) -> Result<()> {
        self.send(Cmd::Shuffle(on))
    }

    pub fn set_repeat(&self, repeat: Repeat) -> Result<()> {
        self.send(Cmd::Repeat(repeat))
    }

    /// Plays the queue entry at `index` (play order).
    pub fn jump(&self, index: usize) -> Result<()> {
        self.send(Cmd::Jump(index))
    }

    /// Plays on `device` (an [`OutputDevice::id`]); `None` follows the system default.
    pub fn set_device(&self, device: Option<String>) -> Result<()> {
        self.send(Cmd::Device(device))
    }

    pub fn devices(&self) -> Result<Vec<OutputDevice>> {
        self.backend.devices()
    }

    pub fn queue(&self) -> Result<QueueView> {
        let (tx, rx) = mpsc::channel();
        self.send(Cmd::Queue(tx))?;
        rx.recv().map_err(|_| Error::Audio("the player stopped".into()))
    }

    /// The latest state.
    pub fn state(&self) -> PlayerState {
        self.state.lock().unwrap_or_else(|e| e.into_inner()).clone()
    }

    pub fn stats(&self) -> PlayerStats {
        PlayerStats { underruns: self.shared.underruns() }
    }
}

impl Drop for Player {
    fn drop(&mut self) {
        let _ = self.tx.send(Cmd::Quit);
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}
