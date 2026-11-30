//! Plays files through the real player on the default output:
//! `cargo run -p tether-core --example play -- [--secs N] [--from S] <file>...`
//! (`--secs`: how long, default 4; `--from`: start that many seconds into the first file).
//!
//! The files' folders are scanned into a scratch library first, so this goes the way the app does (queue, decode,
//! resample, output, play counts). It prints the state as it goes and fails on errors and underruns. Starting near
//! the end of the first of two files shows the change from one to the next on the same stream.

use std::sync::Arc;
use std::time::{Duration, Instant};

use tether_core::db::Db;
use tether_core::library::Library;
use tether_core::player::{Playable, Player, Status};
use tether_core::podcasts::Podcasts;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (mut secs, mut from, mut files) = (4.0, 0.0, vec![]);
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--secs" => secs = args.next().ok_or("--secs N")?.parse()?,
            "--from" => from = args.next().ok_or("--from S")?.parse()?,
            _ => files.push(std::fs::canonicalize(&a)?),
        }
    }
    if files.is_empty() {
        return Err("usage: play [--secs N] [--from S] <file>...".into());
    }

    let scratch = tempfile::tempdir()?;
    let db = Arc::new(Db::open(scratch.path().join("library.sqlite"))?);
    let lib = Library::new(db.clone(), scratch.path().join("art"));
    let pods = Podcasts::new(db, scratch.path().join("podcasts"));
    for f in &files {
        let dir = f.parent().ok_or("no folder")?;
        if !lib.folders()?.iter().any(|x| dir.starts_with(&x.path)) {
            lib.add_folder(dir)?;
        }
    }
    lib.scan(&mut |_| {})?;
    let mut ids = vec![];
    for f in &files {
        ids.push(lib.track_by_path(&f.to_string_lossy())?.ok_or("the scan didn't index a file")?);
    }

    let player = Player::new(lib.clone(), pods, |_| {});
    for d in player.devices()? {
        println!("device: {} ({}){}", d.name, d.id, if d.default { " [default]" } else { "" });
    }
    player.play(ids.iter().map(|id| Playable::Track(*id)).collect(), None)?;
    if from > 0.0 {
        player.seek(from)?;
    }

    let started = Instant::now();
    let (mut last, mut advanced, mut indexes) = (-1.0, 0, vec![]);
    while started.elapsed().as_secs_f64() < secs {
        std::thread::sleep(Duration::from_millis(250));
        let st = player.state();
        if let Some(e) = &st.error {
            return Err(format!("player error: {e}").into());
        }
        let now = st.now.as_ref();
        println!(
            "{:?} #{} {:>6.2}s / {:>6.2}s  {} — {}  file {} Hz {} ch → {}",
            st.status,
            st.index.map(|i| i.to_string()).unwrap_or("-".into()),
            st.position,
            st.duration.unwrap_or(0.0),
            now.map(|n| n.entry.artist.as_str()).unwrap_or(""),
            now.map(|n| n.entry.title.as_str()).unwrap_or(""),
            now.and_then(|n| n.sample_rate).unwrap_or(0),
            now.and_then(|n| n.channels).unwrap_or(0),
            st.output.as_ref().map(|o| format!("{} at {} Hz, {} ch", o.device, o.rate, o.channels)).unwrap_or_default(),
        );
        if st.position != last {
            advanced += 1;
        }
        last = st.position;
        if indexes.last() != Some(&st.index) {
            indexes.push(st.index);
        }
        if st.status == Status::Stopped && started.elapsed() > Duration::from_secs(1) {
            break;
        }
    }
    player.pause()?;
    let underruns = player.stats().underruns;
    let counts: Vec<i64> = ids.iter().map(|id| lib.track(*id).map(|t| t.play_count)).collect::<Result<_, _>>()?;
    println!("underruns: {underruns}; play counts {counts:?}; queue positions {indexes:?}; {advanced} updates moved");
    if underruns > 0 {
        return Err(format!("{underruns} underruns").into());
    }
    if advanced < 2 && counts.iter().all(|c| *c == 0) {
        return Err("the position didn't advance".into());
    }
    Ok(())
}
