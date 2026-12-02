//! Decoding a file to interleaved `f32` samples with symphonia (FLAC, ALAC, AAC, MP3, Vorbis, Opus, WAV, AIFF,
//! in MP4/M4A, Ogg, Matroska, CAF or their own containers). Decoders trim encoder delay and padding where the
//! format records it, which is what makes tracks of an album meet without a gap.

use std::fs::File;
use std::path::Path;
use std::sync::LazyLock;

use symphonia::core::codecs::CodecParameters;
use symphonia::core::codecs::audio::{AudioDecoder, AudioDecoderOptions};
use symphonia::core::codecs::registry::CodecRegistry;
use symphonia::core::common::Tier;
use symphonia::core::errors::Error as SymError;
use symphonia::core::formats::probe::Hint;
use symphonia::core::formats::{FormatOptions, FormatReader, SeekMode, SeekTo, TrackType};
use symphonia::core::io::{MediaSource, MediaSourceStream};
use symphonia::core::meta::MetadataOptions;
use symphonia::core::units::{Time, TimeBase, Timestamp};

use crate::error::{Error, Result};

/// Symphonia's decoders plus the pure-Rust Opus decoder.
static CODECS: LazyLock<CodecRegistry> = LazyLock::new(|| {
    let mut r = CodecRegistry::new();
    symphonia::default::register_enabled_codecs(&mut r);
    r.register_audio_decoder_at_tier::<symphonia_opus::OpusDecoder>(Tier::Fallback);
    r
});

fn audio_err(name: &str, e: SymError) -> Error {
    let what = match &e {
        SymError::Unsupported(_) => "not a format the player can decode",
        _ => "can't decode",
    };
    Error::Audio(format!("{name}: {what} ({e})"))
}

/// An open file, decoding one audio track.
pub struct Decoder {
    format: Box<dyn FormatReader>,
    decoder: Box<dyn AudioDecoder>,
    track_id: u32,
    time_base: Option<TimeBase>,
    /// Of the samples last returned (they can change mid-stream in rare files).
    rate: u32,
    channels: usize,
    duration: Option<f64>,
    buf: Vec<f32>,
    /// Decoded but not returned yet (the first block, read while opening).
    pending: bool,
    /// After a seek: drop samples before this time (seconds).
    skip_to: Option<f64>,
    path: String,
}

impl Decoder {
    /// Opens a file and decodes its first block (so the sample rate and channels are known).
    pub fn open(path: &Path) -> Result<Decoder> {
        let file = File::open(path).map_err(|e| Error::Audio(format!("{}: {e}", path.display())))?;
        let ext = path.extension().and_then(|e| e.to_str());
        Decoder::from_source(Box::new(file), ext, &path.display().to_string())
    }

    /// Opens a source that isn't a file (an episode streaming in), `ext` its file name's extension as a hint.
    pub fn from_source(source: Box<dyn MediaSource>, ext: Option<&str>, name: &str) -> Result<Decoder> {
        let mss = MediaSourceStream::new(source, Default::default());
        let mut hint = Hint::new();
        if let Some(ext) = ext {
            hint.with_extension(ext);
        }
        let format = symphonia::default::get_probe()
            .probe(&hint, mss, FormatOptions::default(), MetadataOptions::default())
            .map_err(|e| audio_err(name, e))?;
        let (decoder, track_id, time_base, duration) = make_decoder(&*format).map_err(|e| audio_err(name, e))?;
        let mut d = Decoder {
            format,
            decoder,
            track_id,
            time_base,
            rate: 0,
            channels: 0,
            duration,
            buf: vec![],
            pending: false,
            skip_to: None,
            path: name.to_string(),
        };
        if d.read_block()? {
            d.pending = true;
        }
        if d.rate == 0 || d.channels == 0 {
            return Err(Error::Audio(format!("{name}: no audio in the file")));
        }
        if d.duration.is_none()
            && let Some(frames) = d.format.tracks().iter().find(|t| t.id == d.track_id).and_then(|t| t.num_frames)
        {
            d.duration = Some(frames as f64 / f64::from(d.rate));
        }
        Ok(d)
    }

    /// The sample rate of the samples [`Decoder::next_block`] returns.
    pub fn rate(&self) -> u32 {
        self.rate
    }

    pub fn channels(&self) -> usize {
        self.channels
    }

    /// The length in seconds, when the file says.
    pub fn duration(&self) -> Option<f64> {
        self.duration
    }

    /// The next block of interleaved samples (at [`Decoder::rate`], [`Decoder::channels`]); `None` at the end.
    pub fn next_block(&mut self) -> Result<Option<&[f32]>> {
        if self.pending {
            self.pending = false;
            return Ok(Some(&self.buf));
        }
        Ok(if self.read_block()? { Some(&self.buf) } else { None })
    }

    /// Seeks to `seconds` (sample-accurate: samples before it are dropped as they decode); returns where it is.
    pub fn seek(&mut self, seconds: f64) -> Result<f64> {
        let seconds = seconds.max(0.0);
        let time = Time::try_from_secs_f64(seconds).unwrap_or_default();
        let seeked = self.format.seek(SeekMode::Accurate, SeekTo::Time { time, track_id: Some(self.track_id) });
        match seeked {
            Ok(to) => {
                self.decoder.reset();
                self.pending = false;
                let at = self.secs(to.required_ts).unwrap_or(seconds);
                self.skip_to = Some(at);
                Ok(at)
            }
            Err(e) => Err(Error::Audio(format!("{}: can't seek ({e})", self.path))),
        }
    }

    fn secs(&self, ts: Timestamp) -> Option<f64> {
        let tb = self.time_base?;
        Some(ts.get() as f64 * f64::from(tb.numer.get()) / f64::from(tb.denom.get()))
    }

    /// Decodes the next non-empty block into `buf`; false at the end of the stream.
    fn read_block(&mut self) -> Result<bool> {
        loop {
            let packet = match self.format.next_packet() {
                Ok(Some(p)) => p,
                Ok(None) => return Ok(false),
                Err(SymError::IoError(e)) if e.kind() == std::io::ErrorKind::UnexpectedEof => return Ok(false),
                Err(SymError::ResetRequired) => {
                    // A new logical stream (chained Ogg): start over with its track.
                    let (decoder, track_id, time_base, _) =
                        make_decoder(&*self.format).map_err(|e| Error::Audio(format!("{}: {e}", self.path)))?;
                    self.decoder = decoder;
                    self.track_id = track_id;
                    self.time_base = time_base;
                    continue;
                }
                Err(e) => return Err(Error::Audio(format!("{}: {e}", self.path))),
            };
            if packet.track_id != self.track_id {
                continue;
            }
            // After a seek, packets that end before the target only feed the decoder.
            let start = self.secs(packet.pts);
            let skip = match (self.skip_to, start) {
                (Some(to), Some(start)) => to - start,
                _ => 0.0,
            };
            let buf = match self.decoder.decode(&packet) {
                Ok(b) => b,
                // A damaged packet: skip it and go on.
                Err(SymError::DecodeError(e)) => {
                    tracing::debug!("{}: skipping a packet: {e}", self.path);
                    continue;
                }
                Err(SymError::IoError(e)) => {
                    tracing::debug!("{}: skipping a packet: {e}", self.path);
                    continue;
                }
                Err(e) => return Err(Error::Audio(format!("{}: {e}", self.path))),
            };
            let spec = buf.spec();
            let rate = spec.rate();
            let channels = spec.channels().count();
            let frames = buf.frames();
            if frames == 0 || channels == 0 {
                continue;
            }
            buf.copy_to_vec_interleaved::<f32>(&mut self.buf);
            self.rate = rate;
            self.channels = channels;
            if skip > 0.0 {
                let drop = ((skip * f64::from(rate)).round() as usize).min(frames);
                if drop == frames {
                    continue;
                }
                self.buf.drain(..drop * channels);
            }
            self.skip_to = None;
            return Ok(true);
        }
    }
}

type Made = (Box<dyn AudioDecoder>, u32, Option<TimeBase>, Option<f64>);

fn make_decoder(format: &dyn FormatReader) -> std::result::Result<Made, SymError> {
    let track = format.default_track(TrackType::Audio).ok_or(SymError::Unsupported("no audio track"))?;
    let Some(CodecParameters::Audio(params)) = &track.codec_params else {
        return Err(SymError::Unsupported("no audio track"));
    };
    let decoder = CODECS.make_audio_decoder(params, &AudioDecoderOptions::default().gapless(true))?;
    let duration = match (track.time_base, track.duration) {
        (Some(tb), Some(d)) => tb.calc_duration(d).map(|t| t.as_secs_f64()),
        _ => None,
    };
    Ok((decoder, track.id, track.time_base, duration))
}
