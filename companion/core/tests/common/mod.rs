//! Test fixtures: small tagged WAV files.
#![allow(dead_code)]

use std::path::{Path, PathBuf};

use lofty::config::WriteOptions;
use lofty::picture::{MimeType, Picture, PictureType};
use lofty::prelude::*;
use lofty::tag::{ItemKey, Tag, TagType};

pub struct T<'a> {
    pub title: &'a str,
    pub artist: &'a str,
    pub album_artist: Option<&'a str>,
    pub album: &'a str,
    pub track: u32,
    pub disc: Option<(u32, u32)>,
    pub art: bool,
}

impl Default for T<'_> {
    fn default() -> Self {
        T {
            title: "Song",
            artist: "Kaito Sora",
            album_artist: None,
            album: "Bright Lanterns",
            track: 1,
            disc: None,
            art: false,
        }
    }
}

/// A WAV of a tenth of a second of noise (seeded by `seed`, so files differ), with ID3v2 tags.
pub fn wav(path: &Path, t: &T, seed: u8) -> PathBuf {
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    let samples = 800u32;
    let data_len = samples * 2;
    let mut b = Vec::new();
    b.extend_from_slice(b"RIFF");
    b.extend_from_slice(&(36 + data_len).to_le_bytes());
    b.extend_from_slice(b"WAVEfmt ");
    b.extend_from_slice(&16u32.to_le_bytes());
    b.extend_from_slice(&1u16.to_le_bytes()); // PCM
    b.extend_from_slice(&1u16.to_le_bytes()); // mono
    b.extend_from_slice(&8000u32.to_le_bytes());
    b.extend_from_slice(&16000u32.to_le_bytes());
    b.extend_from_slice(&2u16.to_le_bytes());
    b.extend_from_slice(&16u16.to_le_bytes());
    b.extend_from_slice(b"data");
    b.extend_from_slice(&data_len.to_le_bytes());
    for i in 0..data_len {
        b.push((i as u8).wrapping_mul(seed).wrapping_add(seed));
    }
    std::fs::write(path, b).unwrap();

    let mut tag = Tag::new(TagType::Id3v2);
    tag.set_title(t.title.into());
    tag.set_artist(t.artist.into());
    tag.set_album(t.album.into());
    tag.set_track(t.track);
    if let Some(aa) = t.album_artist {
        tag.insert_text(ItemKey::AlbumArtist, aa.into());
    }
    if let Some((d, total)) = t.disc {
        tag.set_disk(d);
        tag.set_disk_total(total);
    }
    if t.art {
        let png = b"\x89PNG\r\n\x1a\n fake png bytes".to_vec();
        tag.push_picture(Picture::unchecked(png).pic_type(PictureType::CoverFront).mime_type(MimeType::Png).build());
    }
    tag.save_to_path(path, WriteOptions::default()).unwrap();
    path.to_path_buf()
}

/// A 16-bit PCM WAV of `frames` frames whose samples are `f(frame, channel)` (-1 to 1), tagged like [`wav`].
pub fn pcm_wav(path: &Path, t: &T, rate: u32, channels: u16, frames: u32, f: impl Fn(u32, u16) -> f32) -> PathBuf {
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    let data_len = frames * u32::from(channels) * 2;
    let mut b = Vec::new();
    b.extend_from_slice(b"RIFF");
    b.extend_from_slice(&(36 + data_len).to_le_bytes());
    b.extend_from_slice(b"WAVEfmt ");
    b.extend_from_slice(&16u32.to_le_bytes());
    b.extend_from_slice(&1u16.to_le_bytes());
    b.extend_from_slice(&channels.to_le_bytes());
    b.extend_from_slice(&rate.to_le_bytes());
    b.extend_from_slice(&(rate * u32::from(channels) * 2).to_le_bytes());
    b.extend_from_slice(&(channels * 2).to_le_bytes());
    b.extend_from_slice(&16u16.to_le_bytes());
    b.extend_from_slice(b"data");
    b.extend_from_slice(&data_len.to_le_bytes());
    for i in 0..frames {
        for c in 0..channels {
            let v = (f(i, c).clamp(-1.0, 1.0) * 32767.0).round() as i16;
            b.extend_from_slice(&v.to_le_bytes());
        }
    }
    std::fs::write(path, b).unwrap();
    let mut tag = Tag::new(TagType::Id3v2);
    tag.set_title(t.title.into());
    tag.set_artist(t.artist.into());
    tag.set_album(t.album.into());
    tag.set_track(t.track);
    tag.save_to_path(path, WriteOptions::default()).unwrap();
    path.to_path_buf()
}

/// A podcast feed with `n` episodes (numbered 1..=n, a day apart, newest last in the file's order reversed) served
/// over HTTP along with their audio, at `http://addr/feed.xml`. Returns the address.
pub async fn serve_podcast(title: &str, n: u32) -> std::net::SocketAddr {
    use axum::Router;
    use axum::extract::Path as P;
    use axum::routing::get;
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let mut items = String::new();
    for i in (1..=n).rev() {
        items.push_str(&format!(
            r#"<item><title>Episode {i}: Field Notes</title><guid>ep-{i}</guid>
            <pubDate>{} Nov 2026 10:00:00 GMT</pubDate><itunes:episode>{i}</itunes:episode>
            <itunes:summary>Summary {i}</itunes:summary><itunes:duration>00:30:00</itunes:duration>
            <enclosure url="http://{addr}/audio/{i}.mp3" length="1000" type="audio/mpeg"/></item>"#,
            format_args!("{:02}", i)
        ));
    }
    let feed = format!(
        r#"<?xml version="1.0"?><rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
        <channel><title>{title}</title><link>http://example.com</link><description>A show</description>
        <itunes:author>Host</itunes:author>{items}</channel></rss>"#
    );
    let app = Router::new()
        .route("/feed.xml", get(move || async move { feed.clone() }))
        .route("/audio/{name}", get(|P(name): P<String>| async move { format!("audio bytes of {name} ").repeat(50) }));
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    addr
}
