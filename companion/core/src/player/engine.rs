//! The engine thread: carries out commands, keeps the output buffer filled (decoding the next entry before the
//! current one ends), notices when an entry starts and ends on the output, records plays, and publishes state.
//!
//! The output timeline counts frames written to and played from the shared buffer. Each entry in the buffer is a
//! [`Segment`] starting at some output frame; when playback passes the next segment's start, that entry is now
//! playing. Seeks, skips and stops clear the buffer and start a new timeline segment at once.

use std::collections::{HashMap, VecDeque};
use std::path::PathBuf;
use std::sync::mpsc::{Receiver, RecvTimeoutError};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use super::decode::Decoder;
use super::output::{AudioBackend, AudioOutput, OutputInfo, Shared};
use super::queue::{Queue, Repeat, previous_target};
use super::resample::Resampler;
use super::stream::Stream;
use super::{Cmd, NowPlaying, Playable, PlayerSettings, PlayerState, QueueEntry, QueueView, Status};
use crate::db::now;
use crate::error::{Error, Result};
use crate::library::Library;
use crate::podcasts::{Podcasts, episode_extension};

/// How far ahead the buffer is kept: what the output can play while the engine doesn't get to run (a busy
/// machine) or pulls at once (a device with big buffers). Seeks, skips and pauses don't wait for it (the buffer is
/// cleared, or paused where the output reads it), so it costs only memory.
const BUFFER_SECS: f64 = 2.0;
/// Starting: decode at least this much, and more while within [`START_BUDGET`], before sound starts.
const PREFILL_SECS: f64 = 0.25;
const START_BUDGET: Duration = Duration::from_millis(30);
/// Topping up: decode for at most this long before looking at commands and the output again.
const FILL_BUDGET: Duration = Duration::from_millis(10);
const TICK: Duration = Duration::from_millis(20);
const STATE_EVERY: Duration = Duration::from_millis(250);
const SAVE_POSITION_EVERY: Duration = Duration::from_secs(15);
const SAVE_SETTINGS_AFTER: Duration = Duration::from_secs(1);
/// A track counts as played after half its length or this many seconds, whichever comes first.
const COUNT_AFTER_MAX: f64 = 240.0;
/// Episodes resume where they were left unless that is this close to either end.
const RESUME_MARGIN: f64 = 5.0;

/// An entry in the output buffer.
struct Segment {
    /// Output frame it starts at.
    start: u64,
    pos: usize,
    item: Playable,
    /// Seconds into the entry at `start`.
    offset: f64,
    duration: Option<f64>,
    rate: u32,
    channels: u16,
}

/// The entry being decoded into the buffer (the current one, or the next when it is already ahead).
struct Feeder {
    pos: usize,
    item: Playable,
    dec: Decoder,
    rs: Option<Resampler>,
    /// Where decoding started (after a seek or resume).
    started_at: f64,
    block: Vec<f32>,
    resampled: Vec<f32>,
    mapped: Vec<f32>,
}

impl Feeder {
    /// Decodes a block into the buffer; false at the end of the file.
    fn step(&mut self, shared: &Shared, out: &OutputInfo) -> Result<bool> {
        match self.dec.next_block()? {
            Some(b) => {
                self.block.clear();
                self.block.extend_from_slice(b);
            }
            None => return Ok(false),
        }
        let (rate, ch) = (self.dec.rate(), self.dec.channels());
        let src: &[f32] = if rate == out.rate {
            self.rs = None;
            &self.block
        } else {
            if self.rs.as_ref().map(|r| r.input()) != Some((rate, ch)) {
                self.rs = Some(Resampler::new(rate, out.rate, ch)?);
            }
            self.resampled.clear();
            self.rs.as_mut().unwrap().push(&self.block, &mut self.resampled);
            &self.resampled
        };
        map_channels(src, ch, usize::from(out.channels), &mut self.mapped);
        shared.push(&self.mapped);
        Ok(true)
    }

    /// Writes the resampler's tail (the end of the file).
    fn finish(&mut self, shared: &Shared, out: &OutputInfo) {
        if let Some(rs) = &mut self.rs {
            self.resampled.clear();
            rs.flush(&mut self.resampled);
            map_channels(&self.resampled, rs.input().1, usize::from(out.channels), &mut self.mapped);
            shared.push(&self.mapped);
        }
        self.rs = None;
    }
}

/// Interleaved `input` with `from` channels to `to` channels: mono goes to the first two, extra channels are
/// dropped (front left and right come first), missing ones stay silent, and a mono output gets the average.
pub(crate) fn map_channels(input: &[f32], from: usize, to: usize, out: &mut Vec<f32>) {
    out.clear();
    if from == to {
        out.extend_from_slice(input);
        return;
    }
    let frames = input.len() / from.max(1);
    out.resize(frames * to, 0.0);
    for (i, frame) in input.chunks_exact(from).enumerate() {
        let o = &mut out[i * to..(i + 1) * to];
        if to == 1 {
            o[0] = frame.iter().sum::<f32>() / from as f32;
        } else if from == 1 {
            o[0] = frame[0];
            o[1] = frame[0];
        } else {
            let n = from.min(to);
            o[..n].copy_from_slice(&frame[..n]);
        }
    }
}

/// Listening to the current entry, for counting a play.
#[derive(Default)]
struct Listen {
    item: Option<Playable>,
    /// Frames heard in earlier segments of this play (before a seek).
    frames: u64,
    counted: bool,
}

pub(crate) struct Engine {
    rx: Receiver<Cmd>,
    lib: Library,
    pods: Podcasts,
    backend: Arc<dyn AudioBackend>,
    shared: Arc<Shared>,
    out: Option<Box<dyn AudioOutput>>,
    info: Option<OutputInfo>,
    queue: Queue,
    feeder: Option<Feeder>,
    segments: VecDeque<Segment>,
    status: Status,
    settings: PlayerSettings,
    settings_dirty: Option<Instant>,
    listen: Listen,
    error: Option<String>,
    queue_version: u64,
    entries: HashMap<Playable, QueueEntry>,
    state: Arc<Mutex<PlayerState>>,
    on_state: Box<dyn Fn(&PlayerState) + Send>,
    sent: Option<(PlayerState, Instant)>,
    position_saved: Instant,
}

impl Engine {
    pub(crate) fn new(
        rx: Receiver<Cmd>,
        lib: Library,
        pods: Podcasts,
        backend: Arc<dyn AudioBackend>,
        shared: Arc<Shared>,
        state: Arc<Mutex<PlayerState>>,
        on_state: Box<dyn Fn(&PlayerState) + Send>,
    ) -> Engine {
        let settings: PlayerSettings = lib.db().setting("player").ok().flatten().unwrap_or_default();
        shared.set_volume(settings.volume);
        Engine {
            rx,
            queue: Queue::new(settings.shuffle, settings.repeat),
            lib,
            pods,
            backend,
            shared,
            out: None,
            info: None,
            feeder: None,
            segments: VecDeque::new(),
            status: Status::Stopped,
            settings,
            settings_dirty: None,
            listen: Listen::default(),
            error: None,
            queue_version: 0,
            entries: HashMap::new(),
            state,
            on_state,
            sent: None,
            position_saved: Instant::now(),
        }
    }

    pub(crate) fn run(mut self) {
        self.publish();
        let mut more = false;
        'run: loop {
            // Behind: top up again at once; else wait for a command or the next tick.
            match self.rx.recv_timeout(if more { Duration::ZERO } else { TICK }) {
                Ok(Cmd::Quit) | Err(RecvTimeoutError::Disconnected) => break,
                Ok(cmd) => {
                    self.handle(cmd);
                    while let Ok(cmd) = self.rx.try_recv() {
                        if matches!(cmd, Cmd::Quit) {
                            break 'run;
                        }
                        self.handle(cmd);
                    }
                }
                Err(RecvTimeoutError::Timeout) => {}
            }
            if let Some(e) = self.shared.take_error() {
                self.output_failed(e);
            }
            more = self.fill(0.0, FILL_BUDGET);
            self.tick();
            self.publish();
        }
        self.save_episode_position();
        if self.settings_dirty.is_some() {
            self.save_settings();
        }
        if let Some(o) = &mut self.out {
            o.set_running(false);
        }
    }

    fn handle(&mut self, cmd: Cmd) {
        match cmd {
            Cmd::Play { queue, start } => {
                self.error = None;
                self.save_episode_position();
                let pos = self.queue.set(queue, start);
                self.queue_version += 1;
                match pos {
                    Some(p) => self.start(p, 0.0, true, false, true),
                    None => self.stop(),
                }
            }
            Cmd::Toggle => match self.status {
                Status::Playing => self.pause(),
                _ => self.resume(),
            },
            Cmd::Pause => self.pause(),
            Cmd::Resume => self.resume(),
            Cmd::Stop => self.stop(),
            Cmd::Next => {
                let Some(cur) = self.queue.pos() else { return };
                match self.queue.next(cur) {
                    Some(p) => self.start(p, 0.0, self.status != Status::Paused, false, true),
                    None => self.end_of_queue(),
                }
            }
            Cmd::Previous => {
                let Some(cur) = self.queue.pos() else { return };
                let target = previous_target(&self.queue, cur, self.position());
                self.start(target, 0.0, self.status != Status::Paused, false, target != cur);
            }
            Cmd::Seek(s) => {
                let Some(cur) = self.queue.pos() else { return };
                let keep = self.status != Status::Stopped;
                self.start(cur, s.max(0.0), self.status == Status::Playing, keep, false);
            }
            Cmd::Volume(v) => {
                self.settings.volume = v.clamp(0.0, 1.0);
                self.shared.set_volume(self.settings.volume);
                self.settings_changed();
            }
            Cmd::Shuffle(on) => {
                self.queue.set_shuffle(on);
                self.queue_version += 1;
                self.settings.shuffle = on;
                self.settings_changed();
                self.replan();
            }
            Cmd::Repeat(r) => {
                self.queue.set_repeat(r);
                self.settings.repeat = r;
                self.settings_changed();
                self.replan();
            }
            Cmd::Jump(i) => {
                if i < self.queue.len() {
                    self.error = None;
                    self.start(i, 0.0, true, false, true);
                }
            }
            Cmd::Device(d) => {
                self.settings.device = d;
                self.settings_changed();
                self.reopen_output();
            }
            Cmd::Queue(reply) => {
                let entries = self.queue.in_order().into_iter().map(|i| self.entry(i)).collect();
                let _ = reply.send(QueueView { entries, index: self.queue.pos() });
            }
            Cmd::Quit => {}
        }
    }

    // -----------------------------------------------------------------------------------------------------------
    // Output

    fn ensure_output(&mut self) -> Result<()> {
        if self.out.is_some() {
            return Ok(());
        }
        let opened = match self.backend.open(self.settings.device.as_deref(), self.shared.clone()) {
            Ok(o) => Ok(o),
            Err(e) if self.settings.device.is_some() => {
                self.error = Some(format!("{e}; playing on the default output"));
                self.backend.open(None, self.shared.clone())
            }
            Err(e) => Err(e),
        };
        let out = opened?;
        tracing::info!(
            "audio output: {} at {} Hz, {} channels",
            out.info().device,
            out.info().rate,
            out.info().channels
        );
        self.info = Some(out.info().clone());
        self.out = Some(out);
        Ok(())
    }

    fn set_running(&mut self, running: bool) {
        self.shared.set_paused(!running);
        if let Some(o) = &mut self.out {
            o.set_running(running);
        }
    }

    /// Closes the stream and opens it again (another device, or after an error), carrying on where it was.
    fn reopen_output(&mut self) {
        if self.out.is_none() {
            return;
        }
        let (pos, at, status) = (self.queue.pos(), self.position(), self.status);
        let (played, _) = self.shared.frames();
        if let Some(s) = self.segments.front().filter(|s| Some(s.item) == self.listen.item) {
            self.listen.frames += played.saturating_sub(s.start);
        }
        self.set_running(false);
        self.out = None;
        self.info = None;
        self.feeder = None;
        self.segments.clear();
        match (pos, status) {
            (Some(p), Status::Playing | Status::Paused) => self.start(p, at, status == Status::Playing, true, false),
            _ => {
                if let Err(e) = self.ensure_output() {
                    self.fail(e);
                }
                self.stop();
            }
        }
    }

    fn output_failed(&mut self, e: String) {
        tracing::warn!("audio output: {e}");
        self.error = Some(format!("audio output: {e}"));
        self.reopen_output();
    }

    // -----------------------------------------------------------------------------------------------------------
    // Playback

    /// Starts the entry at `pos` from `at` seconds, playing or paused. `keep_listen`: the same play goes on (a
    /// seek); `resume`: an episode picks up where it was left.
    fn start(&mut self, pos: usize, at: f64, play: bool, keep_listen: bool, resume: bool) {
        if let Err(e) = self.ensure_output() {
            self.fail(e);
            self.stop();
            return;
        }
        let (played, _) = self.shared.frames();
        let keep_listen = keep_listen && self.listen.item.is_some() && self.listen.item == self.queue.at(pos);
        if keep_listen {
            if let Some(s) = self.segments.front().filter(|s| Some(s.item) == self.listen.item) {
                self.listen.frames += played.saturating_sub(s.start);
            }
        } else {
            self.save_episode_position();
        }
        // Silent (not dry) until the new audio is in.
        self.shared.set_paused(true);
        self.feeder = None;
        self.segments.clear();
        self.shared.clear();
        let (mut p, mut at, mut tries) = (pos, at, 0);
        let feeder = loop {
            match self.open(p, at, resume) {
                Ok(f) => break f,
                Err(e) => {
                    self.fail(e);
                    tries += 1;
                    match self.skip_from(p) {
                        Some(n) if tries < self.queue.len() => {
                            p = n;
                            at = 0.0;
                        }
                        _ => {
                            self.queue.set_pos(Some(p));
                            self.stop();
                            return;
                        }
                    }
                }
            }
        };
        let (_, written) = self.shared.frames();
        let seg = self.segment(&feeder, written, feeder.started_at);
        self.segments.push_back(seg);
        if !(keep_listen && p == pos) {
            self.listen = Listen { item: Some(feeder.item), ..Listen::default() };
        }
        self.queue.set_pos(Some(p));
        self.feeder = Some(feeder);
        self.shared.set_expect(true);
        self.position_saved = Instant::now();
        self.fill(PREFILL_SECS, START_BUDGET);
        self.status = if play { Status::Playing } else { Status::Paused };
        self.set_running(play);
    }

    fn pause(&mut self) {
        if self.status == Status::Playing {
            self.status = Status::Paused;
            self.set_running(false);
            self.save_episode_position();
        }
    }

    fn resume(&mut self) {
        match self.status {
            Status::Paused => {
                self.status = Status::Playing;
                self.set_running(true);
            }
            Status::Stopped if !self.queue.is_empty() => {
                let p = self.queue.pos().unwrap_or(0);
                self.error = None;
                self.start(p, 0.0, true, false, true);
            }
            _ => {}
        }
    }

    fn stop(&mut self) {
        self.save_episode_position();
        self.shared.set_expect(false);
        self.feeder = None;
        self.segments.clear();
        self.shared.clear();
        self.status = Status::Stopped;
        self.set_running(false);
        self.listen = Listen::default();
    }

    /// Played to the end of the queue: stopped at its start.
    fn end_of_queue(&mut self) {
        self.stop();
        self.queue.set_pos(if self.queue.is_empty() { None } else { Some(0) });
    }

    /// Where to go after `pos` when it can't be played: onward, wrapping only when repeating.
    fn skip_from(&self, pos: usize) -> Option<usize> {
        match self.queue.repeat() {
            Repeat::Off => (pos + 1 < self.queue.len()).then_some(pos + 1),
            _ => self.queue.next(pos),
        }
    }

    /// A track's file, an episode's download, or an episode streamed from its feed's address.
    fn decoder_of(&self, item: Playable) -> Result<Decoder> {
        match item {
            Playable::Track(id) => Decoder::open(&PathBuf::from(self.lib.track(id)?.path)),
            Playable::Episode(id) => {
                let e = self.pods.episode(id)?;
                match e.local_path.map(PathBuf::from).filter(|p| p.exists()) {
                    Some(p) => Decoder::open(&p),
                    None => {
                        let ext = episode_extension(&e.url, e.mime.as_deref());
                        let stream = Stream::open(self.pods.http(), &e.url)?;
                        Decoder::from_source(Box::new(stream), Some(&ext), &e.title)
                    }
                }
            }
        }
    }

    fn open(&mut self, pos: usize, at: f64, resume: bool) -> Result<Feeder> {
        let item = self.queue.at(pos).ok_or_else(|| Error::NotFound(format!("queue entry {pos}")))?;
        let mut dec = self.decoder_of(item)?;
        let mut at = at;
        if resume
            && at == 0.0
            && let Playable::Episode(id) = item
        {
            let e = self.pods.episode(id)?;
            let end = dec.duration().or(e.duration_s.map(|d| d as f64)).unwrap_or(f64::MAX);
            if let Some(p) = e.position.filter(|p| !e.played && *p > RESUME_MARGIN && *p < end - RESUME_MARGIN) {
                at = p;
            }
        }
        let started_at = if at > 0.0 { dec.seek(at)? } else { 0.0 };
        Ok(Feeder { pos, item, dec, rs: None, started_at, block: vec![], resampled: vec![], mapped: vec![] })
    }

    fn segment(&mut self, f: &Feeder, start: u64, offset: f64) -> Segment {
        let duration = f.dec.duration().or_else(|| self.entry(f.item).duration);
        Segment {
            start,
            pos: f.pos,
            item: f.item,
            offset,
            duration,
            rate: f.dec.rate(),
            channels: f.dec.channels() as u16,
        }
    }

    /// Decodes towards [`BUFFER_SECS`] ahead: at least `min_secs`, then for as long as `budget` allows. True when
    /// it stopped short of the target.
    fn fill(&mut self, min_secs: f64, budget: Duration) -> bool {
        let Some(info) = self.info.clone() else { return false };
        let target = (f64::from(info.rate) * BUFFER_SECS) as u64;
        let min = (f64::from(info.rate) * min_secs) as u64;
        let began = Instant::now();
        while let Some(f) = &mut self.feeder {
            let (played, written) = self.shared.frames();
            let ahead = written.saturating_sub(played);
            if ahead >= target {
                return false;
            }
            if ahead >= min && began.elapsed() >= budget {
                return true;
            }
            match f.step(&self.shared, &info) {
                Ok(true) => {}
                Ok(false) => self.advance(false),
                Err(e) => {
                    self.fail(e);
                    self.advance(true);
                }
            }
        }
        false
    }

    /// The feeder's entry is decoded (or failed): open what comes after it, keeping its resampler when the next
    /// file has the same format so the join stays seamless.
    fn advance(&mut self, failed: bool) {
        let Some(info) = self.info.clone() else { return };
        let Some(mut old) = self.feeder.take() else { return };
        let mut next = if failed { self.skip_from(old.pos) } else { self.queue.after_end(old.pos) };
        let mut tries = 0;
        while let Some(p) = next {
            match self.open(p, 0.0, true) {
                Ok(mut f) => {
                    let same = old.rs.as_ref().map(|r| r.input()) == Some((f.dec.rate(), f.dec.channels()));
                    if same {
                        f.rs = old.rs.take();
                    } else {
                        old.finish(&self.shared, &info);
                    }
                    let (_, written) = self.shared.frames();
                    let seg = self.segment(&f, written, f.started_at);
                    self.segments.push_back(seg);
                    self.feeder = Some(f);
                    return;
                }
                Err(e) => {
                    self.fail(e);
                    tries += 1;
                    next = if tries < self.queue.len() { self.skip_from(p) } else { None };
                }
            }
        }
        old.finish(&self.shared, &info);
        // Nothing more: the buffer drains to the end of the queue.
        self.shared.set_expect(false);
    }

    /// Shuffle or repeat changed: what follows the current entry may be different now. A next entry already in
    /// the buffer is cut off and decoded again from the new order.
    fn replan(&mut self) {
        let Some(pos) = self.queue.pos() else { return };
        if self.segments.is_empty() {
            return;
        }
        if let Some(s) = self.segments.front_mut() {
            s.pos = pos;
        }
        if self.segments.len() == 1
            && let Some(f) = &mut self.feeder
        {
            // Still decoding the current entry.
            f.pos = pos;
            return;
        }
        if let Some(cut) = self.segments.get(1).map(|s| s.start) {
            self.shared.truncate_at(cut);
        }
        self.segments.truncate(1);
        self.feeder = None;
        let Some(next) = self.queue.after_end(pos) else { return };
        match self.open(next, 0.0, true) {
            Ok(f) => {
                let (_, written) = self.shared.frames();
                let seg = self.segment(&f, written, 0.0);
                self.segments.push_back(seg);
                self.feeder = Some(f);
                self.shared.set_expect(true);
            }
            Err(e) => self.fail(e),
        }
    }

    /// Follows the output: entries starting and ending, the end of the queue, counting plays, saving positions.
    fn tick(&mut self) {
        let (played, written) = self.shared.frames();
        while self.segments.len() > 1 && self.segments[1].start <= played {
            self.count_play(self.segments[1].start);
            let old = self.segments.pop_front().unwrap();
            self.ended(old.item);
            let new = &self.segments[0];
            self.listen = Listen { item: Some(new.item), ..Listen::default() };
            self.queue.set_pos(Some(new.pos));
            self.position_saved = Instant::now();
            // Reported even if it also ends before the next tick (several short tracks in one pull).
            self.publish();
        }
        if self.status == Status::Playing && self.feeder.is_none() && played >= written && !self.segments.is_empty() {
            self.count_play(played);
            if let Some(s) = self.segments.pop_front() {
                self.ended(s.item);
            }
            self.end_of_queue();
            return;
        }
        if self.status == Status::Playing {
            self.count_play(played);
            if self.position_saved.elapsed() >= SAVE_POSITION_EVERY {
                self.save_episode_position();
            }
        }
        if self.settings_dirty.is_some_and(|t| t.elapsed() >= SAVE_SETTINGS_AFTER) {
            self.save_settings();
        }
    }

    /// Counts a track as played once it has been heard long enough (same fields as the Q2's play counts).
    fn count_play(&mut self, played: u64) {
        let (Some(seg), Some(info)) = (self.segments.front(), &self.info) else { return };
        let Playable::Track(id) = seg.item else { return };
        if self.listen.counted || self.listen.item != Some(seg.item) {
            return;
        }
        let heard = (self.listen.frames + played.saturating_sub(seg.start)) as f64 / f64::from(info.rate);
        let need = seg.duration.map(|d| (d / 2.0).min(COUNT_AFTER_MAX)).unwrap_or(30.0);
        if heard >= need {
            self.listen.counted = true;
            if let Err(e) = self.lib.add_plays(id, 1, now()) {
                tracing::warn!("recording a play of track {id}: {e}");
            }
        }
    }

    /// An entry played to its end.
    fn ended(&mut self, item: Playable) {
        if let Playable::Episode(id) = item
            && let Err(e) = self.pods.set_played(id, true).and_then(|_| self.pods.set_position(id, 0.0))
        {
            tracing::warn!("marking episode {id} played: {e}");
        }
    }

    fn save_episode_position(&mut self) {
        self.position_saved = Instant::now();
        let Some(Playable::Episode(id)) = self.segments.front().map(|s| s.item) else { return };
        let at = self.position();
        if let Err(e) = self.pods.set_position(id, at) {
            tracing::warn!("saving the position in episode {id}: {e}");
        }
    }

    fn settings_changed(&mut self) {
        self.settings_dirty.get_or_insert_with(Instant::now);
    }

    fn save_settings(&mut self) {
        self.settings_dirty = None;
        if let Err(e) = self.lib.db().set_setting("player", &self.settings) {
            tracing::warn!("saving player settings: {e}");
        }
    }

    fn fail(&mut self, e: Error) {
        tracing::warn!("player: {e}");
        self.error = Some(e.to_string());
    }

    // -----------------------------------------------------------------------------------------------------------
    // State

    fn position(&self) -> f64 {
        let (Some(seg), Some(info)) = (self.segments.front(), &self.info) else { return 0.0 };
        let (played, _) = self.shared.frames();
        let at = seg.offset + played.saturating_sub(seg.start) as f64 / f64::from(info.rate);
        seg.duration.map_or(at, |d| at.min(d))
    }

    fn entry(&mut self, item: Playable) -> QueueEntry {
        if let Some(e) = self.entries.get(&item) {
            return e.clone();
        }
        let e = match item {
            Playable::Track(id) => self.lib.track(id).ok().map(|t| QueueEntry {
                item,
                title: t.title,
                artist: t.artist,
                album: Some(t.album),
                art: t.art,
                duration: t.duration_ms.map(|ms| ms as f64 / 1000.0),
                format: t.format,
            }),
            Playable::Episode(id) => self.pods.episode(id).ok().map(|e| {
                let show = self.pods.show(e.show_id).map(|s| s.title).unwrap_or_default();
                let format = match e.local_path.as_deref() {
                    Some(p) => std::path::Path::new(p)
                        .extension()
                        .map(|x| x.to_string_lossy().to_ascii_lowercase())
                        .unwrap_or_default(),
                    None => episode_extension(&e.url, e.mime.as_deref()),
                };
                QueueEntry {
                    item,
                    title: e.title,
                    artist: show,
                    album: None,
                    art: None,
                    duration: e.duration_s.map(|d| d as f64),
                    format,
                }
            }),
        };
        let e = e.unwrap_or_else(|| QueueEntry {
            item,
            title: "Missing".into(),
            artist: String::new(),
            album: None,
            art: None,
            duration: None,
            format: String::new(),
        });
        self.entries.insert(item, e.clone());
        e
    }

    fn build_state(&mut self) -> PlayerState {
        let seg = self.segments.front().map(|s| (s.item, s.duration, s.rate, s.channels));
        let now = match (seg, self.queue.current()) {
            (Some((item, _, rate, ch)), _) => {
                Some(NowPlaying { entry: self.entry(item), sample_rate: Some(rate), channels: Some(ch) })
            }
            (None, Some(item)) => Some(NowPlaying { entry: self.entry(item), sample_rate: None, channels: None }),
            _ => None,
        };
        let duration = seg.and_then(|s| s.1).or(now.as_ref().and_then(|n| n.entry.duration));
        PlayerState {
            status: self.status,
            index: self.queue.pos(),
            now,
            position: self.position(),
            duration,
            volume: self.settings.volume,
            shuffle: self.queue.shuffle(),
            repeat: self.queue.repeat(),
            queue_len: self.queue.len(),
            queue_version: self.queue_version,
            device: self.settings.device.clone(),
            output: self.info.clone(),
            error: self.error.clone(),
        }
    }

    /// Sends the state when something changed, and every [`STATE_EVERY`] while playing.
    fn publish(&mut self) {
        let st = self.build_state();
        let changed = match &self.sent {
            None => true,
            Some((last, at)) => {
                let moved = PlayerState { position: last.position, ..st.clone() } != *last;
                moved || (st.status == Status::Playing && at.elapsed() >= STATE_EVERY)
            }
        };
        *self.state.lock().unwrap_or_else(|e| e.into_inner()) = st.clone();
        if changed {
            (self.on_state)(&st);
            self.sent = Some((st, Instant::now()));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::map_channels;

    #[test]
    fn channel_mapping() {
        let mut out = vec![];
        map_channels(&[0.1, 0.2], 1, 2, &mut out);
        assert_eq!(out, [0.1, 0.1, 0.2, 0.2]);
        map_channels(&[0.2, 0.4, 0.6, 0.8], 2, 1, &mut out);
        assert!((out[0] - 0.3).abs() < 1e-6 && (out[1] - 0.7).abs() < 1e-6);
        map_channels(&[1.0, 2.0, 3.0, 4.0, 5.0, 6.0], 6, 2, &mut out);
        assert_eq!(out, [1.0, 2.0]);
        map_channels(&[1.0, 2.0], 2, 4, &mut out);
        assert_eq!(out, [1.0, 2.0, 0.0, 0.0]);
        map_channels(&[1.0, 2.0], 2, 2, &mut out);
        assert_eq!(out, [1.0, 2.0]);
    }
}
