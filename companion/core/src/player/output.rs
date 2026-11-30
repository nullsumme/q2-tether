//! Where samples go: one output stream that stays open while tracks change (that is what keeps an album gapless),
//! fed from a shared buffer. [`CpalBackend`] is the sound card (cpal, on a thread of its own); [`NullBackend`]
//! plays into nothing at real-time pace (tests and CI, where there may be no audio device).

use std::collections::VecDeque;
use std::str::FromStr;
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, mpsc};
use std::time::{Duration, Instant};

use serde::Serialize;

use crate::error::{Error, Result};

/// An output device.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct OutputDevice {
    /// Stable across runs (`host:device`), for `set_device`.
    pub id: String,
    pub name: String,
    /// The system's default output now.
    pub default: bool,
}

/// The stream the player feeds.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct OutputInfo {
    pub device: String,
    pub rate: u32,
    pub channels: u16,
}

/// Opens output streams.
pub trait AudioBackend: Send + Sync {
    fn devices(&self) -> Result<Vec<OutputDevice>>;
    /// Opens a stream on `device` (`None`: the system default) that plays what `shared` holds. The stream starts
    /// stopped.
    fn open(&self, device: Option<&str>, shared: Arc<Shared>) -> Result<Box<dyn AudioOutput>>;
}

/// An open stream; dropping it closes it.
pub trait AudioOutput: Send {
    fn info(&self) -> &OutputInfo;
    /// Starts or stops pulling samples.
    fn set_running(&mut self, running: bool);
}

struct Ring {
    buf: VecDeque<f32>,
    channels: usize,
    /// Frames played and written since the stream opened (the output timeline).
    played: u64,
    written: u64,
    /// Audio is expected (playing, more to come): running dry is an underrun.
    expect: bool,
}

/// The buffer between the player and the stream, with the output side's volume, pause and error report.
pub struct Shared {
    ring: Mutex<Ring>,
    paused: AtomicBool,
    gain: AtomicU32,
    underruns: AtomicU64,
    error: Mutex<Option<String>>,
}

impl Default for Shared {
    fn default() -> Self {
        Shared {
            ring: Mutex::new(Ring { buf: VecDeque::new(), channels: 2, played: 0, written: 0, expect: false }),
            paused: AtomicBool::new(true),
            gain: AtomicU32::new(1f32.to_bits()),
            underruns: AtomicU64::new(0),
            error: Mutex::new(None),
        }
    }
}

impl Shared {
    fn ring(&self) -> std::sync::MutexGuard<'_, Ring> {
        self.ring.lock().unwrap_or_else(|e| e.into_inner())
    }

    /// Fills an output buffer (interleaved, the stream's channels): queued samples times the volume, silence when
    /// paused or dry.
    pub fn render<T: cpal::Sample + cpal::FromSample<f32>>(&self, out: &mut [T]) {
        if self.paused.load(Ordering::Relaxed) {
            out.fill(T::EQUILIBRIUM);
            return;
        }
        let gain = f32::from_bits(self.gain.load(Ordering::Relaxed));
        let mut r = self.ring();
        let ch = r.channels.max(1);
        let frames = (out.len() / ch).min(r.buf.len() / ch);
        let n = frames * ch;
        for (o, s) in out[..n].iter_mut().zip(r.buf.drain(..n)) {
            *o = T::from_sample(s * gain);
        }
        r.played += frames as u64;
        if n < out.len() {
            out[n..].fill(T::EQUILIBRIUM);
            if r.expect {
                self.underruns.fetch_add(1, Ordering::Relaxed);
            }
        }
    }

    /// Reports a stream error (the player reopens the output).
    pub fn report_error(&self, message: String) {
        *self.error.lock().unwrap_or_else(|e| e.into_inner()) = Some(message);
    }

    /// Counts an underrun reported by the backend.
    pub fn report_underrun(&self) {
        self.underruns.fetch_add(1, Ordering::Relaxed);
    }

    pub(crate) fn take_error(&self) -> Option<String> {
        self.error.lock().unwrap_or_else(|e| e.into_inner()).take()
    }

    pub fn underruns(&self) -> u64 {
        self.underruns.load(Ordering::Relaxed)
    }

    pub(crate) fn set_paused(&self, paused: bool) {
        self.paused.store(paused, Ordering::Relaxed);
    }

    /// `level` 0–1, applied as gain `level²` (closer to how loud it sounds).
    pub(crate) fn set_volume(&self, level: f32) {
        let l = level.clamp(0.0, 1.0);
        self.gain.store((l * l).to_bits(), Ordering::Relaxed);
    }

    /// A fresh stream: empty, with its channel count.
    pub(crate) fn reset(&self, channels: usize) {
        let mut r = self.ring();
        r.buf.clear();
        r.channels = channels.max(1);
        r.played = 0;
        r.written = 0;
        r.expect = false;
    }

    pub(crate) fn push(&self, samples: &[f32]) {
        let mut r = self.ring();
        r.written += (samples.len() / r.channels) as u64;
        r.buf.extend(samples);
    }

    /// Drops everything not played yet.
    pub(crate) fn clear(&self) {
        let mut r = self.ring();
        r.buf.clear();
        r.written = r.played;
    }

    /// Drops what is queued past output frame `frame`.
    pub(crate) fn truncate_at(&self, frame: u64) {
        let mut r = self.ring();
        if frame >= r.written {
            return;
        }
        let keep = frame.saturating_sub(r.played) as usize * r.channels;
        r.buf.truncate(keep);
        r.written = r.played + (r.buf.len() / r.channels) as u64;
    }

    pub(crate) fn set_expect(&self, expect: bool) {
        self.ring().expect = expect;
    }

    /// (played, written) frames.
    pub(crate) fn frames(&self) -> (u64, u64) {
        let r = self.ring();
        (r.played, r.written)
    }
}

// ---------------------------------------------------------------------------------------------------------------
// cpal

/// The computer's sound outputs, through cpal.
pub struct CpalBackend;

fn cpal_err(what: &str, e: impl std::fmt::Display) -> Error {
    Error::Audio(format!("{what}: {e}"))
}

impl AudioBackend for CpalBackend {
    fn devices(&self) -> Result<Vec<OutputDevice>> {
        use cpal::traits::{DeviceTrait, HostTrait};
        let host = cpal::default_host();
        let default = host.default_output_device().and_then(|d| d.id().ok());
        let mut out = vec![];
        for d in host.output_devices().map_err(|e| cpal_err("audio devices", e))? {
            let Ok(id) = d.id() else { continue };
            let name = d.description().map(|x| x.name().to_string()).unwrap_or_else(|_| d.to_string());
            out.push(OutputDevice { default: default.as_ref() == Some(&id), id: id.to_string(), name });
        }
        Ok(out)
    }

    fn open(&self, device: Option<&str>, shared: Arc<Shared>) -> Result<Box<dyn AudioOutput>> {
        let (ready_tx, ready_rx) = mpsc::sync_channel(1);
        let (ctl_tx, ctl_rx) = mpsc::channel::<bool>();
        let device = device.map(String::from);
        std::thread::Builder::new()
            .name("tether-audio-out".into())
            .spawn(move || {
                use cpal::traits::StreamTrait;
                let stream = match build_cpal(device.as_deref(), shared) {
                    Ok((stream, info)) => {
                        let _ = ready_tx.send(Ok(info));
                        stream
                    }
                    Err(e) => {
                        let _ = ready_tx.send(Err(e));
                        return;
                    }
                };
                // Runs until the output is dropped.
                for running in ctl_rx {
                    let r = if running { stream.play() } else { stream.pause() };
                    if let Err(e) = r {
                        tracing::warn!("audio output: {e}");
                    }
                }
            })
            .map_err(Error::Io)?;
        let info = ready_rx.recv().map_err(|_| Error::Audio("the audio output thread stopped".into()))??;
        Ok(Box::new(CpalOutput { ctl: ctl_tx, info }))
    }
}

struct CpalOutput {
    ctl: mpsc::Sender<bool>,
    info: OutputInfo,
}

impl AudioOutput for CpalOutput {
    fn info(&self) -> &OutputInfo {
        &self.info
    }

    fn set_running(&mut self, running: bool) {
        let _ = self.ctl.send(running);
    }
}

fn build_cpal(device: Option<&str>, shared: Arc<Shared>) -> Result<(cpal::Stream, OutputInfo)> {
    use cpal::traits::{DeviceTrait, HostTrait};
    let host = cpal::default_host();
    let dev = match device {
        Some(id) => cpal::DeviceId::from_str(id)
            .ok()
            .and_then(|id| host.device_by_id(&id))
            .ok_or_else(|| Error::NotFound(format!("audio device {id}")))?,
        None => host.default_output_device().ok_or_else(|| Error::Audio("no audio output device".into()))?,
    };
    let name = dev.description().map(|d| d.name().to_string()).unwrap_or_else(|_| dev.to_string());
    let supported = dev.default_output_config().map_err(|e| cpal_err(&name, e))?;
    let config = supported.config();
    let info = OutputInfo { device: name.clone(), rate: config.sample_rate, channels: config.channels };
    shared.reset(usize::from(config.channels));
    let stream = match supported.sample_format() {
        cpal::SampleFormat::F32 => stream::<f32>(&dev, config, shared),
        cpal::SampleFormat::F64 => stream::<f64>(&dev, config, shared),
        cpal::SampleFormat::I16 => stream::<i16>(&dev, config, shared),
        cpal::SampleFormat::I32 => stream::<i32>(&dev, config, shared),
        cpal::SampleFormat::U16 => stream::<u16>(&dev, config, shared),
        cpal::SampleFormat::I8 => stream::<i8>(&dev, config, shared),
        cpal::SampleFormat::U8 => stream::<u8>(&dev, config, shared),
        other => return Err(Error::Audio(format!("{name}: unsupported sample format {other}"))),
    }
    .map_err(|e| cpal_err(&name, e))?;
    Ok((stream, info))
}

fn stream<T>(dev: &cpal::Device, config: cpal::StreamConfig, shared: Arc<Shared>) -> Result<cpal::Stream, cpal::Error>
where
    T: cpal::SizedSample + cpal::FromSample<f32> + Send + 'static,
{
    use cpal::traits::DeviceTrait;
    let errors = shared.clone();
    dev.build_output_stream::<T, _, _>(
        config,
        move |out: &mut [T], _| shared.render(out),
        move |e| {
            if e.kind() == cpal::ErrorKind::Xrun {
                errors.report_underrun();
            } else {
                errors.report_error(e.to_string());
            }
        },
        None,
    )
}

// ---------------------------------------------------------------------------------------------------------------
// Null

/// An output that plays into nothing at real-time pace (times `speed`), keeping what it played when asked to.
#[derive(Clone)]
pub struct NullBackend {
    pub rate: u32,
    pub channels: u16,
    /// 1.0 is real time.
    pub speed: f64,
    /// Every sample played, when set.
    pub capture: Option<Arc<Mutex<Vec<f32>>>>,
    /// Pull in irregular bursts, waking after a pseudo-random 1 ms to this long each time (a device with big
    /// buffers, or a machine too busy to run the player often) instead of every 5 ms.
    pub bursts: Option<Duration>,
}

impl NullBackend {
    pub fn new(rate: u32, channels: u16) -> NullBackend {
        NullBackend { rate, channels, speed: 1.0, capture: None, bursts: None }
    }
}

impl AudioBackend for NullBackend {
    fn devices(&self) -> Result<Vec<OutputDevice>> {
        Ok(vec![OutputDevice { id: "null".into(), name: "Null output".into(), default: true }])
    }

    fn open(&self, device: Option<&str>, shared: Arc<Shared>) -> Result<Box<dyn AudioOutput>> {
        if let Some(d) = device.filter(|d| *d != "null") {
            return Err(Error::NotFound(format!("audio device {d}")));
        }
        shared.reset(usize::from(self.channels));
        let running = Arc::new(AtomicBool::new(false));
        let alive = Arc::new(AtomicBool::new(true));
        let (r, a, me) = (running.clone(), alive.clone(), self.clone());
        std::thread::Builder::new()
            .name("tether-null-out".into())
            .spawn(move || {
                // 5 ms periods, like a small device buffer; samples are owed by elapsed time while running.
                let mut buf = vec![0f32; 0];
                let mut last = Instant::now();
                let mut owed = 0f64;
                let mut was_running = false;
                let mut seed = 0x2545_f491_4f6c_dd1du64;
                while a.load(Ordering::Relaxed) {
                    let period = match me.bursts {
                        Some(max) => {
                            seed ^= seed << 13;
                            seed ^= seed >> 7;
                            seed ^= seed << 17;
                            let ms = max.as_millis().max(1) as u64;
                            Duration::from_millis(1 + seed % ms)
                        }
                        None => Duration::from_millis(5),
                    };
                    std::thread::sleep(period);
                    let now = Instant::now();
                    let dt = now - last;
                    last = now;
                    let running = r.load(Ordering::Relaxed);
                    let counted = was_running;
                    was_running = running;
                    if !running || !counted {
                        // Time from before it started doesn't count.
                        continue;
                    }
                    owed += dt.as_secs_f64() * f64::from(me.rate) * me.speed;
                    let frames = owed.floor() as usize;
                    owed -= frames as f64;
                    buf.resize(frames * usize::from(me.channels), 0.0);
                    shared.render(&mut buf);
                    if let Some(c) = &me.capture {
                        c.lock().unwrap().extend_from_slice(&buf);
                    }
                }
            })
            .map_err(Error::Io)?;
        Ok(Box::new(NullOutput {
            running,
            alive,
            info: OutputInfo { device: "Null output".into(), rate: self.rate, channels: self.channels },
        }))
    }
}

struct NullOutput {
    running: Arc<AtomicBool>,
    alive: Arc<AtomicBool>,
    info: OutputInfo,
}

impl AudioOutput for NullOutput {
    fn info(&self) -> &OutputInfo {
        &self.info
    }

    fn set_running(&mut self, running: bool) {
        self.running.store(running, Ordering::Relaxed);
    }
}

impl Drop for NullOutput {
    fn drop(&mut self) {
        self.alive.store(false, Ordering::Relaxed);
    }
}
