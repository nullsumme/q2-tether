//! The desktop player: decoding the formats the library holds, and the engine end to end on a null output (no
//! audio hardware needed).

mod common;

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use common::{T, pcm_wav};
use tether_core::db::Db;
use tether_core::library::{Library, TrackFilter};
use tether_core::player::decode::Decoder;
use tether_core::player::{NullBackend, Playable, Player, PlayerState, Repeat, Status};
use tether_core::podcasts::Podcasts;

fn fixture(name: &str) -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures").join(name)
}

/// All of a file's samples.
fn decode_all(path: &Path) -> (Decoder, Vec<f32>) {
    let mut d = Decoder::open(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    let mut all = vec![];
    while let Some(b) = d.next_block().unwrap() {
        all.extend_from_slice(b);
    }
    (d, all)
}

fn rms(s: &[f32]) -> f32 {
    (s.iter().map(|v| v * v).sum::<f32>() / s.len() as f32).sqrt()
}

#[test]
fn decodes_every_library_format() {
    // Half a second of a 440 Hz sine at 1/8 amplitude, made with ffmpeg (see the file names for the codec).
    // Lossless and gapless-capable files come out at their exact length; AAC in MP4 keeps its encoder delay.
    for (name, rate, slack) in [
        ("tone.flac", 22_050, 0),
        ("tone-alac.m4a", 22_050, 0),
        ("tone.aiff", 22_050, 0),
        ("tone.mp3", 22_050, 1_200),
        ("tone.ogg", 22_050, 300),
        ("tone-aac.m4a", 22_050, 3_100),
        ("tone.opus", 48_000, 1_000),
    ] {
        let (d, s) = decode_all(&fixture(name));
        assert_eq!((d.rate(), d.channels()), (rate, 1), "{name}");
        let frames = s.len() as i64;
        let want = i64::from(rate) / 2;
        assert!((frames - want).abs() <= slack, "{name}: {frames} frames, want {want} ± {slack}");
        let level = rms(&s[s.len() / 4..s.len() * 3 / 4]);
        assert!((0.07..0.11).contains(&level), "{name}: RMS {level}, want about 0.088");
        let dur = d.duration().unwrap_or_else(|| panic!("{name}: no duration"));
        assert!((dur - 0.5).abs() < 0.08, "{name}: duration {dur}");
    }
}

#[test]
fn wav_decodes_exactly_and_seeks_to_the_sample() {
    let d = tempfile::tempdir().unwrap();
    let ramp = |i: u32, c: u16| (i % 1000) as f32 / 1000.0 * if c == 0 { 0.5 } else { -0.5 };
    let path = pcm_wav(&d.path().join("ramp.wav"), &T::default(), 44_100, 2, 30_000, ramp);
    let (dec, s) = decode_all(&path);
    assert_eq!((dec.rate(), dec.channels()), (44_100, 2));
    assert_eq!(s.len(), 60_000);
    assert!((s[2 * 999] - ramp(999, 0)).abs() < 1e-3);

    let mut dec = Decoder::open(&path).unwrap();
    let at = dec.seek(0.5).unwrap();
    assert!((at - 0.5).abs() < 1.0 / 44_100.0, "seeked to {at}");
    let mut rest = vec![];
    while let Some(b) = dec.next_block().unwrap() {
        rest.extend_from_slice(b);
    }
    assert_eq!(rest.len(), 2 * (30_000 - 22_050));
    assert!((rest[0] - ramp(22_050, 0)).abs() < 1e-3, "{} vs {}", rest[0], ramp(22_050, 0));
    assert!((rest[1] - ramp(22_050, 1)).abs() < 1e-3);
}

#[test]
fn not_audio_is_an_error() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("x.flac");
    std::fs::write(&p, b"this is not a flac file at all").unwrap();
    assert!(Decoder::open(&p).is_err());
    assert!(Decoder::open(&d.path().join("missing.mp3")).is_err());
}

// ---------------------------------------------------------------------------------------------------------------
// The engine on a null output

struct Rig {
    _dir: tempfile::TempDir,
    lib: Library,
    player: Player,
    capture: Arc<Mutex<Vec<f32>>>,
    states: Arc<Mutex<Vec<(Instant, PlayerState)>>>,
    tracks: Vec<i64>,
}

/// An album of `n` tracks (`frames` long at `rate`, track `i` a constant `levels[i]`), scanned, and a player
/// on a null output at 48 kHz stereo running `speed` times real time.
fn rig(rate: u32, channels: u16, frames: u32, levels: &[f32], speed: f64) -> Rig {
    rig_with(rate, channels, frames, levels, speed, None)
}

/// [`rig`] with an output that pulls in bursts of up to `bursts`.
fn rig_with(rate: u32, channels: u16, frames: u32, levels: &[f32], speed: f64, bursts: Option<Duration>) -> Rig {
    let dir = tempfile::tempdir().unwrap();
    let music = dir.path().join("Music");
    for (i, level) in levels.iter().enumerate() {
        let title = format!("Track {}", i + 1);
        let t = T { title: &title, track: i as u32 + 1, ..T::default() };
        pcm_wav(&music.join(format!("{:02}.wav", i + 1)), &t, rate, channels, frames, |_, _| *level);
    }
    let db = Arc::new(Db::open(dir.path().join("db.sqlite")).unwrap());
    let lib = Library::new(db.clone(), dir.path().join("art"));
    let pods = Podcasts::new(db, dir.path().join("podcasts"));
    lib.add_folder(&music).unwrap();
    lib.scan(&mut |_| {}).unwrap();
    let tracks = lib.tracks(&TrackFilter::default()).unwrap().into_iter().map(|t| t.id).collect();
    let capture = Arc::new(Mutex::new(vec![]));
    let backend = NullBackend { rate: 48_000, channels: 2, speed, capture: Some(capture.clone()), bursts };
    let states = Arc::new(Mutex::new(vec![]));
    let s = states.clone();
    let player = Player::with_backend(lib.clone(), pods, Arc::new(backend), move |st| {
        s.lock().unwrap().push((Instant::now(), st.clone()))
    });
    player.set_volume(1.0).unwrap();
    Rig { _dir: dir, lib, player, capture, states, tracks }
}

fn wait(p: &Player, what: &str, ok: impl Fn(&PlayerState) -> bool) -> PlayerState {
    let start = Instant::now();
    loop {
        let st = p.state();
        if ok(&st) {
            return st;
        }
        assert!(start.elapsed() < Duration::from_secs(10), "timed out waiting for {what}; state {st:?}");
        std::thread::sleep(Duration::from_millis(5));
    }
}

/// Waits until a state the player sent (not only the latest) matches: short entries can start and end between
/// two looks at the latest state.
fn wait_sent(r: &Rig, what: &str, ok: impl Fn(&PlayerState) -> bool) -> PlayerState {
    let start = Instant::now();
    loop {
        if let Some((_, st)) = r.states.lock().unwrap().iter().find(|(_, s)| ok(s)) {
            return st.clone();
        }
        assert!(
            start.elapsed() < Duration::from_secs(10),
            "timed out waiting for {what}; state {:?}",
            r.player.state()
        );
        std::thread::sleep(Duration::from_millis(5));
    }
}

/// The queue positions the player reported, in order, without repeats.
fn positions_sent(r: &Rig) -> Vec<Option<usize>> {
    let mut out: Vec<Option<usize>> = vec![];
    for (_, s) in r.states.lock().unwrap().iter() {
        if out.last() != Some(&s.index) {
            out.push(s.index);
        }
    }
    out
}

/// The captured samples without the silence before and after.
fn trimmed(c: &Mutex<Vec<f32>>, threshold: f32) -> Vec<f32> {
    let c = c.lock().unwrap();
    let first = c.iter().position(|v| v.abs() > threshold).unwrap_or(0) & !1;
    let last = c.iter().rposition(|v| v.abs() > threshold).map(|i| (i | 1) + 1).unwrap_or(0);
    c[first..last].to_vec()
}

#[test]
fn an_album_plays_through_without_a_gap() {
    let r = rig(48_000, 2, 14_400, &[0.25, -0.25], 4.0);
    let album = r.lib.albums().unwrap()[0].id;
    r.player.play_album(album, None).unwrap();
    wait_sent(&r, "the second track", |s| s.index == Some(1) && s.status == Status::Playing);
    let end = wait(&r.player, "the end of the album", |s| s.status == Status::Stopped);
    assert_eq!(end.index, Some(0), "back at the start of the queue");
    assert_eq!(end.error, None);

    // Same rate as the output: every sample arrives, back to back.
    let s = trimmed(&r.capture, 0.01);
    assert_eq!(s.len(), 2 * 2 * 14_400, "frames played");
    assert!(s[..2 * 14_400].iter().all(|v| (v - 0.25).abs() < 1e-3), "track 1 intact");
    assert!(s[2 * 14_400..].iter().all(|v| (v + 0.25).abs() < 1e-3), "track 2 follows at once");
    assert_eq!(r.player.stats().underruns, 0);

    // Both counted, as the Q2's journal would count them.
    for id in &r.tracks {
        let t = r.lib.track(*id).unwrap();
        assert_eq!(t.play_count, 1, "{}", t.title);
        assert!(t.last_played.is_some());
    }
    let indexes: Vec<_> = r.states.lock().unwrap().iter().map(|(_, s)| s.index).collect();
    assert!(indexes.contains(&Some(0)) && indexes.contains(&Some(1)));
}

#[test]
fn other_rates_are_resampled_without_a_gap() {
    // 44.1 kHz mono into a 48 kHz stereo stream.
    let r = rig(44_100, 1, 13_230, &[0.25, 0.3], 4.0);
    let album = r.lib.albums().unwrap()[0].id;
    r.player.play_album(album, Some(0)).unwrap();
    let st = wait_sent(&r, "playing", |s| s.status == Status::Playing && s.now.is_some());
    assert_eq!(st.now.as_ref().unwrap().sample_rate, Some(44_100));
    assert_eq!(st.output.as_ref().unwrap().rate, 48_000);
    wait(&r.player, "the end of the album", |s| s.status == Status::Stopped);

    let s = trimmed(&r.capture, 0.1);
    let frames = s.len() as i64 / 2;
    let want = 2 * 14_400;
    assert!((frames - want).abs() <= 8, "{frames} frames, want {want}");
    assert!(s.iter().all(|v| *v > 0.1), "no gap or dropout between the tracks");
    assert!(s.chunks(2).all(|f| f[0] == f[1]), "mono goes to both channels");
}

#[test]
fn next_previous_seek_pause_repeat_and_shuffle() {
    // Three six-second tracks, at twice real time.
    let r = rig(48_000, 2, 6 * 48_000, &[0.1, 0.2, 0.3], 2.0);
    let p = &r.player;
    p.play_tracks(&r.tracks, Some(1)).unwrap();
    wait(p, "track 2", |s| s.index == Some(1) && s.status == Status::Playing);

    p.next().unwrap();
    wait(p, "track 3", |s| s.index == Some(2));
    // Within three seconds, previous goes back a track ...
    p.previous().unwrap();
    wait(p, "track 2 again", |s| s.index == Some(1) && s.position < 1.0);
    // ... after them it restarts the track.
    p.seek(4.0).unwrap();
    let st = wait(p, "the seek", |s| s.position >= 4.0);
    assert!(st.position < 4.6, "{}", st.position);
    p.previous().unwrap();
    let st = wait(p, "the restart", |s| s.position < 1.0);
    assert_eq!(st.index, Some(1));

    p.pause().unwrap();
    let a = wait(p, "paused", |s| s.status == Status::Paused).position;
    std::thread::sleep(Duration::from_millis(300));
    assert!((p.state().position - a).abs() < 0.01, "the position holds while paused");
    p.resume().unwrap();
    wait(p, "playing again", |s| s.status == Status::Playing && s.position > a + 0.2);

    // About four updates a second while playing.
    let t0 = Instant::now();
    std::thread::sleep(Duration::from_millis(1000));
    let n = r.states.lock().unwrap().iter().filter(|(at, _)| *at >= t0).count();
    assert!((3..=8).contains(&n), "{n} state updates in a second");

    // Repeat one: the end of the track starts it again.
    p.set_repeat(Repeat::One).unwrap();
    p.seek(5.5).unwrap();
    wait(p, "near the end", |s| s.position >= 5.5);
    let st = wait(p, "the repeat", |s| s.position < 1.0);
    assert_eq!((st.index, st.repeat), (Some(1), Repeat::One));

    // Shuffle keeps the current track and moves it to the front.
    let current = p.state().now.unwrap().entry.item;
    p.set_shuffle(true).unwrap();
    let st = wait(p, "shuffled", |s| s.shuffle);
    assert_eq!((st.index, st.now.unwrap().entry.item), (Some(0), current));
    let q = p.queue().unwrap();
    assert_eq!(q.entries.len(), 3);
    assert_eq!(q.entries[0].item, current);
    assert_eq!(q.index, Some(0));

    p.stop().unwrap();
    wait(p, "stopped", |s| s.status == Status::Stopped);
    assert_eq!(p.stats().underruns, 0);
}

#[test]
fn a_track_counts_after_half_of_it() {
    // Two four-second tracks at eight times real time: skip the first after about a second of it.
    let r = rig(48_000, 2, 4 * 48_000, &[0.1, 0.2], 8.0);
    r.player.play_tracks(&r.tracks, None).unwrap();
    wait(&r.player, "playing", |s| s.status == Status::Playing && s.position > 0.8);
    r.player.next().unwrap();
    wait(&r.player, "the end", |s| s.status == Status::Stopped);
    let counts: Vec<i64> = r.tracks.iter().map(|id| r.lib.track(*id).unwrap().play_count).collect();
    assert_eq!(counts, [0, 1]);
}

#[test]
fn a_missing_file_is_skipped_with_an_error() {
    let r = rig(48_000, 2, 4_800, &[0.1, 0.2], 4.0);
    let first = r.lib.track(r.tracks[0]).unwrap();
    std::fs::remove_file(&first.path).unwrap();
    r.player.play(vec![Playable::Track(r.tracks[0]), Playable::Track(r.tracks[1])], None).unwrap();
    let st = wait_sent(&r, "the second track", |s| s.index == Some(1) && s.status == Status::Playing);
    assert!(st.error.as_deref().is_some_and(|e| e.contains("01.wav")), "{:?}", st.error);
    wait(&r.player, "the end", |s| s.status == Status::Stopped);
}

#[test]
fn volume_and_settings_are_remembered() {
    let r = rig(48_000, 2, 4_800, &[0.5], 4.0);
    r.player.set_volume(0.5).unwrap();
    r.player.set_repeat(Repeat::All).unwrap();
    r.player.play_tracks(&r.tracks, None).unwrap();
    wait_sent(&r, "playing", |s| s.status == Status::Playing);
    std::thread::sleep(Duration::from_millis(150));
    r.player.stop().unwrap();
    // Gain is the level squared.
    let s = trimmed(&r.capture, 0.01);
    assert!(s.iter().all(|v| (v - 0.125).abs() < 1e-3), "{:?}", &s[..4]);
    let st = r.player.state();
    assert_eq!((st.volume, st.repeat), (0.5, Repeat::All));
    let Rig { player, lib, .. } = r;
    drop(player); // saves the settings
    let saved: tether_core::player::PlayerSettings = lib.db().setting("player").unwrap().unwrap();
    assert_eq!((saved.volume, saved.repeat), (0.5, Repeat::All));
}

// ---------------------------------------------------------------------------------------------------------------
// Stress: an output that pulls in big irregular bursts (a device with large buffers, or a machine too busy to run
// the engine for a while: to the buffer both look the same).

#[test]
fn short_tracks_pulled_in_bursts_are_each_reported_and_counted() {
    // Eight 50 ms tracks; one pull can take several of them, ends included.
    let levels: Vec<f32> = (1..=8).map(|i| i as f32 / 10.0).collect();
    let r = rig_with(48_000, 2, 2_400, &levels, 2.0, Some(Duration::from_millis(120)));
    let album = r.lib.albums().unwrap()[0].id;
    r.player.play_album(album, None).unwrap();
    wait_sent(&r, "the end of the album", |s| s.status == Status::Stopped && s.queue_len == 8);

    let s = trimmed(&r.capture, 0.01);
    assert_eq!(s.len(), 2 * 8 * 2_400, "frames played");
    for (i, level) in levels.iter().enumerate() {
        let track = &s[i * 2 * 2_400..(i + 1) * 2 * 2_400];
        assert!(track.iter().all(|v| (v - level).abs() < 1e-3), "track {} intact and in its place", i + 1);
    }
    let mut want: Vec<Option<usize>> = (0..8).map(Some).collect();
    want.insert(0, None);
    want.push(Some(0));
    assert_eq!(positions_sent(&r), want, "every track reported as it started");
    for id in &r.tracks {
        assert_eq!(r.lib.track(*id).unwrap().play_count, 1);
    }
    assert_eq!(r.player.stats().underruns, 0);
}

#[test]
fn long_bursts_dont_run_the_buffer_dry() {
    // Pulls of up to 0.8 s of audio at once (200 ms at four times real time), resampling 44.1 kHz on the way.
    let r = rig_with(44_100, 1, 3 * 44_100, &[0.25, 0.3], 4.0, Some(Duration::from_millis(200)));
    let album = r.lib.albums().unwrap()[0].id;
    r.player.play_album(album, None).unwrap();
    wait_sent(&r, "the second track", |s| s.index == Some(1) && s.status == Status::Playing);
    wait_sent(&r, "the end of the album", |s| s.status == Status::Stopped && s.index == Some(0) && s.position == 0.0);
    wait(&r.player, "stopped", |s| s.status == Status::Stopped);

    assert_eq!(r.player.stats().underruns, 0);
    let s = trimmed(&r.capture, 0.1);
    assert!(s.iter().all(|v| *v > 0.1), "no gap or dropout");
    let frames = s.len() as i64 / 2;
    assert!((frames - 2 * 3 * 48_000).abs() <= 8, "{frames} frames");
    for id in &r.tracks {
        assert_eq!(r.lib.track(*id).unwrap().play_count, 1);
    }
}
