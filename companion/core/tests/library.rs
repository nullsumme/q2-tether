//! The library: scanning, rescans, selections, playlists.

mod common;

use std::path::Path;
use std::sync::Arc;

use common::{T, wav};
use tether_core::db::Db;
use tether_core::library::*;

fn lib(dir: &std::path::Path) -> Library {
    Library::new(Arc::new(Db::open(dir.join("db.sqlite")).unwrap()), dir.join("art"))
}

#[test]
fn scan_reads_tags_and_art() {
    let d = tempfile::tempdir().unwrap();
    let music = d.path().join("Music");
    wav(&music.join("Kaito Sora/Bright Lanterns/01.wav"), &T { title: "Lantern", art: true, ..T::default() }, 1);
    wav(&music.join("Kaito Sora/Bright Lanterns/02.wav"), &T { title: "Breakwater", track: 2, ..T::default() }, 2);
    wav(
        &music.join("Mix/03.wav"),
        &T {
            title: "Guest",
            artist: "Someone",
            album_artist: Some("Various Artists"),
            album: "Mix",
            track: 3,
            ..T::default()
        },
        3,
    );
    std::fs::write(music.join("Mix/cover.jpg"), b"jpeg").unwrap();
    std::fs::write(music.join("Mix/notes.txt"), b"not audio").unwrap();
    std::fs::write(music.join("Mix/._03.wav"), b"AppleDouble").unwrap();

    let lib = lib(d.path());
    lib.add_folder(&music).unwrap();
    let mut progress = vec![];
    let r = lib.scan(&mut |p| progress.push(p.done)).unwrap();
    assert_eq!((r.added, r.updated, r.removed, r.unchanged), (3, 0, 0, 0), "{:?}", r.errors);
    assert_eq!(progress.last(), Some(&3));

    let albums = lib.albums().unwrap();
    assert_eq!(albums.len(), 2);
    let bl = albums.iter().find(|a| a.title == "Bright Lanterns").unwrap();
    assert_eq!((bl.artist.as_str(), bl.tracks), ("Kaito Sora", 2));
    let art = Path::new(bl.art.as_deref().unwrap());
    assert!(art.parent().unwrap().ends_with("art"), "embedded art goes to the cache");
    let mix = albums.iter().find(|a| a.title == "Mix").unwrap();
    assert_eq!(mix.artist, "Various Artists");
    assert!(mix.art.as_deref().unwrap().ends_with("cover.jpg"), "folder art is used in place");

    let tracks = lib.tracks(&TrackFilter { album_id: Some(bl.id), ..Default::default() }).unwrap();
    assert_eq!(tracks.iter().map(|t| t.title.as_str()).collect::<Vec<_>>(), ["Lantern", "Breakwater"]);
    assert_eq!(tracks[0].format, "wav");
    assert_eq!(tracks[0].sample_rate, Some(8000));
    assert_eq!(tracks[0].duration_ms, Some(100));
    let artists = lib.artists().unwrap();
    assert_eq!(artists.iter().map(|a| a.name.as_str()).collect::<Vec<_>>(), ["Kaito Sora", "Various Artists"]);
    assert_eq!(lib.tracks(&TrackFilter { search: Some("break".into()), ..Default::default() }).unwrap().len(), 1);
}

#[test]
fn rescan_is_incremental() {
    let d = tempfile::tempdir().unwrap();
    let music = d.path().join("Music");
    let a = wav(&music.join("A/01.wav"), &T { title: "One", ..T::default() }, 1);
    let b = wav(&music.join("A/02.wav"), &T { title: "Two", track: 2, ..T::default() }, 2);
    let lib = lib(d.path());
    lib.add_folder(&music).unwrap();
    lib.scan(&mut |_| {}).unwrap();

    let r = lib.scan(&mut |_| {}).unwrap();
    assert_eq!((r.added, r.updated, r.removed, r.unchanged), (0, 0, 0, 2));

    std::thread::sleep(std::time::Duration::from_millis(20));
    wav(&a, &T { title: "One (Remaster)", ..T::default() }, 9);
    std::fs::remove_file(&b).unwrap();
    wav(&music.join("A/03.wav"), &T { title: "Three", track: 3, ..T::default() }, 3);
    let r = lib.scan(&mut |_| {}).unwrap();
    assert_eq!((r.added, r.updated, r.removed, r.unchanged), (1, 1, 1, 0));
    let titles: Vec<String> = lib.tracks(&TrackFilter::default()).unwrap().into_iter().map(|t| t.title).collect();
    assert_eq!(titles, ["One (Remaster)", "Three"]);

    // A folder that is gone (an unplugged drive) keeps its tracks.
    let away = d.path().join("Away");
    std::fs::rename(&music, &away).unwrap();
    let r = lib.scan(&mut |_| {}).unwrap();
    assert_eq!((r.added, r.updated, r.removed, r.errors.len()), (0, 0, 0, 1));
    assert_eq!(lib.tracks(&TrackFilter::default()).unwrap().len(), 2);
    std::fs::rename(&away, &music).unwrap();
    // So does one that is suddenly empty (an unmounted share's mount point).
    std::fs::rename(&music, &away).unwrap();
    std::fs::create_dir(&music).unwrap();
    let r = lib.scan(&mut |_| {}).unwrap();
    assert_eq!((r.removed, r.errors.len()), (0, 1));
    assert_eq!(lib.tracks(&TrackFilter::default()).unwrap().len(), 2);
    std::fs::remove_dir(&music).unwrap();
    std::fs::rename(&away, &music).unwrap();

    // Removing the folder empties the library; the files stay.
    lib.remove_folder(lib.folders().unwrap()[0].id).unwrap();
    assert!(lib.albums().unwrap().is_empty());
    assert!(a.exists());
}

#[test]
fn selections() {
    let d = tempfile::tempdir().unwrap();
    let music = d.path().join("Music");
    for (i, title) in ["One", "Two", "Three"].iter().enumerate() {
        wav(&music.join(format!("A/0{i}.wav")), &T { title, track: i as u32 + 1, ..T::default() }, i as u8 + 1);
    }
    wav(&music.join("B/01.wav"), &T { title: "Other", album: "Paper Satellites", ..T::default() }, 7);
    let lib = lib(d.path());
    lib.add_folder(&music).unwrap();
    lib.scan(&mut |_| {}).unwrap();
    let albums = lib.albums().unwrap();
    let a = albums.iter().find(|x| x.title == "Bright Lanterns").unwrap().id;
    let b = albums.iter().find(|x| x.title == "Paper Satellites").unwrap().id;
    let state = |id| lib.album(id).unwrap().on_device;
    let tracks = lib.tracks(&TrackFilter { album_id: Some(a), ..Default::default() }).unwrap();

    lib.set_on_device(Item::Album(a), true).unwrap();
    assert_eq!(state(a), OnDevice::On);
    lib.set_on_device(Item::Track(tracks[1].id), false).unwrap();
    assert_eq!(state(a), OnDevice::Partial);
    let wanted: Vec<String> = lib.wanted_tracks().unwrap().into_iter().map(|(t, _)| t.title).collect();
    assert_eq!(wanted, ["One", "Three"]);
    lib.set_on_device(Item::Track(tracks[1].id), true).unwrap();
    assert_eq!(state(a), OnDevice::On);
    lib.set_on_device(Item::Album(a), false).unwrap();
    assert_eq!(state(a), OnDevice::Off);

    lib.set_on_device(Item::Track(tracks[0].id), true).unwrap();
    assert_eq!(state(a), OnDevice::Partial);
    let other = lib.tracks(&TrackFilter { album_id: Some(b), ..Default::default() }).unwrap()[0].id;
    let p = lib.create_playlist("Evening", &[other, tracks[2].id]).unwrap();
    lib.set_on_device(Item::Playlist(p), true).unwrap();
    let wanted = lib.wanted_tracks().unwrap();
    let reasons: Vec<(&str, &str)> = wanted.iter().map(|(t, r)| (t.title.as_str(), r.as_str())).collect();
    assert_eq!(
        reasons,
        [("One", "Track switched on"), ("Three", "In playlist Evening"), ("Other", "In playlist Evening")]
    );
    assert!(lib.playlists().unwrap()[0].on_device);
}

#[test]
fn m3u_import() {
    let d = tempfile::tempdir().unwrap();
    let music = d.path().join("Music");
    wav(&music.join("A/01.wav"), &T { title: "One", ..T::default() }, 1);
    wav(&music.join("A/02.wav"), &T { title: "Two", track: 2, ..T::default() }, 2);
    let lib = lib(d.path());
    lib.add_folder(&music).unwrap();
    lib.scan(&mut |_| {}).unwrap();
    let abs = dunce::canonicalize(music.join("A/01.wav")).unwrap();
    let m3u = music.join("Mix.m3u8");
    std::fs::write(
        &m3u,
        format!("#EXTM3U\n#EXTINF:1,Two\nA\\02.wav\n{}\nhttp://radio/stream\nA/missing.wav\n", abs.display()),
    )
    .unwrap();
    let (id, missing) = lib.import_m3u(&m3u).unwrap();
    assert_eq!(missing, ["http://radio/stream", "A/missing.wav"]);
    let titles: Vec<String> = lib
        .tracks(&TrackFilter { playlist_id: Some(id), ..Default::default() })
        .unwrap()
        .into_iter()
        .map(|t| t.title)
        .collect();
    assert_eq!(titles, ["Two", "One"]);
    // Importing again replaces it.
    let (again, _) = lib.import_m3u(&m3u).unwrap();
    assert_eq!(again, id);
    assert_eq!(lib.playlists().unwrap().len(), 1);
}
