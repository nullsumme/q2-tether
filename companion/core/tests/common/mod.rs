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
