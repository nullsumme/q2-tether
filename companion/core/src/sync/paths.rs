//! Card paths, built exactly as `docs/protocol.md` "Paths" says: `Music/<album artist or artist>/<album>/<NN title>.<ext>`
//! (`D-NN` on multi-disc albums), `Podcasts/<show>/<NNN title>.<ext>` (the episode number, else the publication date),
//! `_explaylist_data/<name>.m3u`; NFC, FAT-refused characters and trailing dots or spaces replaced with `_`, segments
//! at most 255 bytes, paths at most 1024. [`PathSet`] adds ` (2)`, ` (3)` when two items meet at one path, comparing
//! without case because FAT and exFAT do.

use std::collections::HashSet;

use unicode_normalization::UnicodeNormalization;

const MAX_SEGMENT: usize = 255;
const MAX_PATH: usize = 1024;

/// One path segment, made safe for the card.
pub fn sanitize_segment(s: &str) -> String {
    let mut out: String = s
        .nfc()
        .map(|c| if c.is_control() || "\"*:<>?|\\/".contains(c) { '_' } else { c })
        .collect::<String>()
        .trim()
        .to_string();
    // Trailing dots and spaces become `_`; a leading dot would hide the file.
    let kept = out.trim_end_matches(['.', ' ']).len();
    let trailing = out.len() - kept;
    out.truncate(kept);
    out.extend(std::iter::repeat_n('_', trailing));
    if out.starts_with('.') {
        out.replace_range(..1, "_");
    }
    if out.is_empty() {
        out.push('_');
    }
    truncate_bytes(&out, MAX_SEGMENT)
}

/// `s` cut to at most `max` bytes on a character boundary, without leaving a trailing dot or space.
fn truncate_bytes(s: &str, max: usize) -> String {
    if s.len() <= max {
        return s.to_string();
    }
    let mut end = max;
    while !s.is_char_boundary(end) {
        end -= 1;
    }
    let cut = s[..end].trim_end_matches(['.', ' ']);
    if cut.is_empty() { "_".into() } else { cut.into() }
}

/// A file name `<stem>.<ext>` with the stem shortened so the name fits `max` bytes.
fn file_name(stem: &str, ext: &str, max: usize) -> String {
    let ext = sanitize_segment(&ext.to_ascii_lowercase());
    let stem = sanitize_segment(stem);
    let room = max.saturating_sub(ext.len() + 1).max(1);
    format!("{}.{ext}", truncate_bytes(&stem, room))
}

/// Joins `top/dirs.../file`, shortening the file's stem when the whole path would pass 1024 bytes.
fn join(top: &str, dirs: &[String], stem: &str, ext: &str) -> String {
    let prefix = std::iter::once(top.to_string()).chain(dirs.iter().cloned()).collect::<Vec<_>>().join("/");
    let room = MAX_PATH.saturating_sub(prefix.len() + 1).min(MAX_SEGMENT);
    format!("{prefix}/{}", file_name(stem, ext, room))
}

/// What a music path is built from.
#[derive(Clone, Debug, Default)]
pub struct MusicPathParts<'a> {
    pub album_artist: Option<&'a str>,
    pub artist: &'a str,
    pub album: &'a str,
    pub disc_no: Option<i64>,
    pub disc_total: Option<i64>,
    pub track_no: Option<i64>,
    pub title: &'a str,
    pub ext: &'a str,
}

/// `Music/<album artist or artist>/<album>/<NN title>.<ext>`; `D-NN` on a multi-disc album; no number without one.
pub fn music_path(p: &MusicPathParts) -> String {
    let artist = p.album_artist.filter(|a| !a.trim().is_empty()).unwrap_or(p.artist);
    let multi_disc = p.disc_total.is_some_and(|t| t > 1) || p.disc_no.is_some_and(|d| d > 1);
    let stem = match (p.track_no.filter(|n| *n > 0), multi_disc) {
        (Some(n), true) => format!("{}-{n:02} {}", p.disc_no.unwrap_or(1), p.title),
        (Some(n), false) => format!("{n:02} {}", p.title),
        (None, _) => p.title.to_string(),
    };
    join("Music", &[sanitize_segment(artist), sanitize_segment(p.album)], &stem, p.ext)
}

/// `Podcasts/<show>/<NNN title>.<ext>`: the episode number, else the publication date (`YYYY-MM-DD`, UTC).
pub fn podcast_path(show: &str, number: Option<i64>, published: Option<i64>, title: &str, ext: &str) -> String {
    let prefix = match (number.filter(|n| *n >= 0), published) {
        (Some(n), _) => format!("{n:03} "),
        (None, Some(t)) => {
            chrono::DateTime::from_timestamp(t, 0).map(|d| d.format("%Y-%m-%d ").to_string()).unwrap_or_default()
        }
        (None, None) => String::new(),
    };
    join("Podcasts", &[sanitize_segment(show)], &format!("{prefix}{title}"), ext)
}

/// `_explaylist_data/<name>.m3u`.
pub fn playlist_path(name: &str) -> String {
    join("_explaylist_data", &[], name, "m3u")
}

/// Paths in use on the card (or planned), compared without case.
#[derive(Default, Debug)]
pub struct PathSet {
    taken: HashSet<String>,
}

fn key(path: &str) -> String {
    path.nfc().collect::<String>().to_lowercase()
}

impl PathSet {
    pub fn insert(&mut self, path: &str) {
        self.taken.insert(key(path));
    }

    pub fn contains(&self, path: &str) -> bool {
        self.taken.contains(&key(path))
    }

    /// `path`, or the first of `… (2).ext`, `… (3).ext` that is free; the result is taken.
    pub fn claim(&mut self, path: &str) -> String {
        let mut candidate = path.to_string();
        let mut n = 2;
        while self.contains(&candidate) {
            candidate = with_suffix(path, n);
            n += 1;
        }
        self.insert(&candidate);
        candidate
    }
}

/// `dir/name (n).ext`, keeping within the segment limit.
pub fn with_suffix(path: &str, n: u32) -> String {
    let (dir, name) = path.rsplit_once('/').unwrap_or(("", path));
    let (stem, ext) = name.rsplit_once('.').unwrap_or((name, ""));
    let suffix = format!(" ({n})");
    let room = MAX_SEGMENT.saturating_sub(suffix.len() + ext.len() + 1);
    let stem = truncate_bytes(stem, room);
    let name = if ext.is_empty() { format!("{stem}{suffix}") } else { format!("{stem}{suffix}.{ext}") };
    if dir.is_empty() { name } else { format!("{dir}/{name}") }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn track<'a>(title: &'a str, n: Option<i64>) -> MusicPathParts<'a> {
        MusicPathParts {
            artist: "Kaito Sora",
            album: "Bright Lanterns",
            track_no: n,
            title,
            ext: "M4A",
            ..Default::default()
        }
    }

    #[test]
    fn music() {
        assert_eq!(music_path(&track("Lantern", Some(1))), "Music/Kaito Sora/Bright Lanterns/01 Lantern.m4a");
        assert_eq!(music_path(&track("Lantern", None)), "Music/Kaito Sora/Bright Lanterns/Lantern.m4a");
        let p = MusicPathParts {
            album_artist: Some("Various Artists"),
            disc_no: Some(2),
            disc_total: Some(2),
            ..track("X", Some(3))
        };
        assert_eq!(music_path(&p), "Music/Various Artists/Bright Lanterns/2-03 X.m4a");
        let p = MusicPathParts { artist: "AC/DC", album: "What?: Live.", ..track("Who* <me> | \"you\"", Some(12)) };
        assert_eq!(music_path(&p), "Music/AC_DC/What__ Live_/12 Who_ _me_ _ _you_.m4a");
    }

    #[test]
    fn segments() {
        assert_eq!(sanitize_segment("  .hidden  "), "_hidden");
        assert_eq!(sanitize_segment("..."), "___");
        assert_eq!(sanitize_segment(""), "_");
        assert_eq!(sanitize_segment("a\tb\u{0}c"), "a_b_c");
        assert_eq!(sanitize_segment("Bjo\u{308}rk"), "Bj\u{f6}rk");
        let long = "é".repeat(200);
        let s = sanitize_segment(&long);
        assert!(s.len() <= 255 && s.chars().all(|c| c == 'é'));
        let p = music_path(&track(&"x".repeat(400), Some(1)));
        let name = p.rsplit('/').next().unwrap();
        assert_eq!(name.len(), 255);
        assert!(name.ends_with(".m4a"));
    }

    #[test]
    fn podcasts() {
        assert_eq!(
            podcast_path("The Long Interview", Some(40), None, "A Year of Field Notes", "mp3"),
            "Podcasts/The Long Interview/040 A Year of Field Notes.mp3"
        );
        assert_eq!(podcast_path("S", None, Some(1764330000), "News", "mp3"), "Podcasts/S/2025-11-28 News.mp3");
        assert_eq!(playlist_path("Evening: Mix"), "_explaylist_data/Evening_ Mix.m3u");
    }

    #[test]
    fn collisions() {
        let mut set = PathSet::default();
        assert_eq!(set.claim("Music/A/B/01 X.flac"), "Music/A/B/01 X.flac");
        assert_eq!(set.claim("Music/a/b/01 x.flac"), "Music/a/b/01 x (2).flac");
        assert_eq!(set.claim("Music/A/B/01 X.flac"), "Music/A/B/01 X (3).flac");
    }
}
