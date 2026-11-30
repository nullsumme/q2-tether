//! Streaming sample-rate conversion with rubato's FFT resampler (fixed ratio, high quality): blocks of any size go
//! in, the converted samples come out, the resampler's start-up delay is dropped and its tail is flushed at the end,
//! so a track keeps its exact length.

use rubato::audioadapter_buffers::direct::InterleavedSlice;
use rubato::{Fft, FixedSync, Indexing, Resampler as _};

use crate::error::{Error, Result};

const CHUNK: usize = 1024;

pub struct Resampler {
    inner: Fft<f32>,
    from: u32,
    to: u32,
    channels: usize,
    /// Input not converted yet (interleaved).
    pending: Vec<f32>,
    out: Vec<f32>,
    /// Start-up delay frames still to drop.
    delay: usize,
    frames_in: u64,
    frames_out: u64,
}

impl Resampler {
    pub fn new(from: u32, to: u32, channels: usize) -> Result<Resampler> {
        let inner = Fft::<f32>::new(from as usize, to as usize, CHUNK, channels, FixedSync::Input)
            .map_err(|e| Error::Audio(format!("resampler {from} → {to} Hz: {e}")))?;
        let delay = inner.output_delay();
        let out = vec![0.0; inner.output_frames_max() * channels];
        Ok(Resampler {
            inner,
            from,
            to,
            channels,
            pending: Vec::with_capacity(CHUNK * channels * 2),
            out,
            delay,
            frames_in: 0,
            frames_out: 0,
        })
    }

    /// The input rate and channels it converts.
    pub fn input(&self) -> (u32, usize) {
        (self.from, self.channels)
    }

    /// Converts `input` (interleaved), appending what is ready to `dst`.
    pub fn push(&mut self, input: &[f32], dst: &mut Vec<f32>) {
        self.pending.extend_from_slice(input);
        self.frames_in += (input.len() / self.channels) as u64;
        let need = self.inner.input_frames_next();
        let mut offset = 0;
        while (self.pending.len() / self.channels) - offset >= need {
            let n = self.run(offset, None, dst);
            offset += n;
        }
        self.pending.drain(..offset * self.channels);
    }

    /// Converts what is left and the resampler's tail, appending to `dst`; then it starts over.
    pub fn flush(&mut self, dst: &mut Vec<f32>) {
        let expected = (self.frames_in as f64 * f64::from(self.to) / f64::from(self.from)).round() as u64;
        let left = self.pending.len() / self.channels;
        if left > 0 {
            self.run(0, Some(left), dst);
            self.pending.clear();
        }
        // Pump silence until the delayed tail is out.
        let mut guard = 0;
        while self.frames_out < expected && guard < 64 {
            self.run(0, Some(0), dst);
            guard += 1;
        }
        let extra = (self.frames_out.saturating_sub(expected) as usize) * self.channels;
        dst.truncate(dst.len().saturating_sub(extra));
        self.inner.reset();
        self.delay = self.inner.output_delay();
        self.frames_in = 0;
        self.frames_out = 0;
    }

    /// One `process_into_buffer` call from `pending[offset..]`; returns the input frames it took.
    fn run(&mut self, offset: usize, partial: Option<usize>, dst: &mut Vec<f32>) -> usize {
        let ch = self.channels;
        let need = self.inner.input_frames_next();
        // A partial call still reads `need` frames' worth of buffer (missing ones count as silence).
        let padded: Vec<f32>;
        let input: &[f32] = if partial.is_some() {
            let have = (self.pending.len() / ch).saturating_sub(offset).min(need);
            let mut p = vec![0.0; need * ch];
            p[..have * ch].copy_from_slice(&self.pending[offset * ch..(offset + have) * ch]);
            padded = p;
            &padded
        } else {
            &self.pending[offset * ch..(offset + need) * ch]
        };
        let frames_out = self.out.len() / ch;
        let (Ok(inp), Ok(mut outp)) =
            (InterleavedSlice::new(input, ch, need), InterleavedSlice::new_mut(&mut self.out, ch, frames_out))
        else {
            return need;
        };
        let mut indexing = Indexing::new();
        if let Some(p) = partial {
            indexing = indexing.partial_len(p);
        }
        let (took, made) = match self.inner.process_into_buffer(&inp, &mut outp, Some(&indexing)) {
            Ok(r) => r,
            Err(e) => {
                tracing::warn!("resampler: {e}");
                return need;
            }
        };
        let drop = made.min(self.delay);
        self.delay -= drop;
        dst.extend_from_slice(&self.out[drop * ch..made * ch]);
        self.frames_out += (made - drop) as u64;
        took
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sine(rate: u32, secs: f64, channels: usize) -> Vec<f32> {
        let n = (f64::from(rate) * secs) as usize;
        (0..n)
            .flat_map(|i| {
                let v = (2.0 * std::f64::consts::PI * 440.0 * i as f64 / f64::from(rate)).sin() as f32 * 0.5;
                std::iter::repeat_n(v, channels)
            })
            .collect()
    }

    #[test]
    fn keeps_the_length_in_odd_sized_blocks() {
        for (from, to) in [(44_100, 48_000), (96_000, 48_000), (192_000, 44_100), (22_050, 48_000)] {
            let input = sine(from, 0.73, 2);
            let mut r = Resampler::new(from, to, 2).unwrap();
            let mut out = vec![];
            for block in input.chunks(2 * 333) {
                r.push(block, &mut out);
            }
            r.flush(&mut out);
            let want = 0.73 * f64::from(from) * f64::from(to) / f64::from(from);
            let got = (out.len() / 2) as f64;
            assert!((got - want).abs() <= 1.0, "{from} → {to}: {got} frames, want {want}");
            // The middle is a clean sine of the same loudness (no start-up silence shifted in).
            let mid = &out[out.len() / 4..out.len() / 2];
            let peak = mid.iter().fold(0f32, |m, v| m.max(v.abs()));
            assert!((peak - 0.5).abs() < 0.05, "{from} → {to}: peak {peak}");
        }
    }

    #[test]
    fn starts_without_delay() {
        let input = sine(44_100, 0.2, 1);
        let mut r = Resampler::new(44_100, 48_000, 1).unwrap();
        let mut out = vec![];
        r.push(&input, &mut out);
        r.flush(&mut out);
        // A sine starting at 0 rises right away: the first few ms aren't silence.
        let first = out[..48].iter().fold(0f32, |m, v| m.max(v.abs()));
        assert!(first > 0.1, "the output starts with silence ({first})");
    }
}
