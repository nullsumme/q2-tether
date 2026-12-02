//! Podcasts: subscriptions by feed URL, their episodes, downloads into an app-managed folder, and per-show rules
//! for what goes to the Q2, what happens to what was played there, and what stays on this computer.
//!
//! Rules are evaluated by [`Podcasts::wanted_on_device`] for the sync planner and by [`Podcasts::housekeeping`] for
//! downloads and clean-up. An episode the Q2 asked to keep (`pinned = 1`) stays on it; one the Q2 asked to remove
//! (`pinned = -1`) doesn't come back.

use std::borrow::Cow;
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::{Duration, Instant};

use futures_util::StreamExt;
use rusqlite::{OptionalExtension, Row, params};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use tokio::io::AsyncWriteExt;

use crate::db::{Db, now};
use crate::error::{Error, Result};

/// What of a show goes to the Q2.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum DeviceRule {
    /// The newest `n` episodes not played yet.
    LatestUnplayed,
    /// The newest `n` episodes.
    Latest,
    /// Every episode downloaded on this computer.
    AllDownloaded,
    None,
}

/// What happens to an episode once it was played on the Q2.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum PlayedRule {
    /// It leaves at the next sync.
    Remove,
    /// It stays until the rule drops it or the Q2 asks to remove it.
    Keep,
}

/// What stays on this computer.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum LocalRule {
    /// New episodes are downloaded when the feed is refreshed.
    DownloadNew,
    /// Nothing is downloaded ahead; the sync fetches what the Q2 needs and the download is kept only while the Q2 has it.
    StreamOnly,
    /// New episodes are downloaded and deleted `local_days` after downloading.
    DeleteAfterDays,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Rules {
    pub device: DeviceRule,
    /// `n` for `LatestUnplayed` and `Latest`.
    pub device_n: u32,
    pub played: PlayedRule,
    pub local: LocalRule,
    pub local_days: u32,
}

impl Default for Rules {
    fn default() -> Self {
        Rules {
            device: DeviceRule::LatestUnplayed,
            device_n: 5,
            played: PlayedRule::Remove,
            local: LocalRule::DownloadNew,
            local_days: 30,
        }
    }
}

fn enum_str<T: Serialize>(v: &T) -> String {
    serde_json::to_value(v).ok().and_then(|v| v.as_str().map(String::from)).unwrap_or_default()
}

fn enum_from<T: serde::de::DeserializeOwned>(s: String) -> rusqlite::Result<T> {
    serde_json::from_value(serde_json::Value::String(s.clone()))
        .map_err(|_| rusqlite::Error::InvalidColumnType(0, s, rusqlite::types::Type::Text))
}

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Show {
    pub id: i64,
    pub feed_url: String,
    pub title: String,
    pub author: Option<String>,
    pub description: Option<String>,
    pub image_url: Option<String>,
    pub link: Option<String>,
    pub last_checked: Option<i64>,
    pub rules: Rules,
    pub episodes: i64,
    pub unplayed: i64,
    pub downloaded: i64,
}

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Episode {
    pub id: i64,
    pub show_id: i64,
    pub guid: String,
    pub title: String,
    pub description: Option<String>,
    /// Unix seconds.
    pub published: Option<i64>,
    /// The episode number from the feed (`itunes:episode`).
    pub number: Option<i64>,
    pub url: String,
    pub mime: Option<String>,
    pub duration_s: Option<i64>,
    /// The download, when there is one.
    pub local_path: Option<String>,
    pub size: Option<i64>,
    pub sha256: Option<String>,
    pub played: bool,
    pub position: Option<f64>,
    /// 1: kept on the Q2, -1: removed on the Q2, 0: the rules decide.
    pub pinned: i64,
}

/// An episode the rules want on the Q2.
#[derive(Clone, Debug, Serialize)]
pub struct WantedEpisode {
    pub episode: Episode,
    pub show: String,
    pub reason: String,
}

/// What [`Podcasts::housekeeping`] did.
#[derive(Clone, Debug, Default, Serialize, PartialEq, Eq)]
pub struct Housekeeping {
    pub downloaded: Vec<i64>,
    pub deleted: Vec<i64>,
    pub failed: Vec<(i64, String)>,
}

const SHOW_COLS: &str = "s.id, s.feed_url, s.title, s.author, s.description, s.image_url, s.link, s.last_checked,
    s.device_rule, s.device_n, s.played_rule, s.local_rule, s.local_days,
    (SELECT COUNT(*) FROM episodes e WHERE e.show_id = s.id),
    (SELECT COUNT(*) FROM episodes e WHERE e.show_id = s.id AND e.played = 0),
    (SELECT COUNT(*) FROM episodes e WHERE e.show_id = s.id AND e.local_path IS NOT NULL)";

fn show_row(r: &Row) -> rusqlite::Result<Show> {
    Ok(Show {
        id: r.get(0)?,
        feed_url: r.get(1)?,
        title: r.get(2)?,
        author: r.get(3)?,
        description: r.get(4)?,
        image_url: r.get(5)?,
        link: r.get(6)?,
        last_checked: r.get(7)?,
        rules: Rules {
            device: enum_from(r.get(8)?)?,
            device_n: r.get(9)?,
            played: enum_from(r.get(10)?)?,
            local: enum_from(r.get(11)?)?,
            local_days: r.get(12)?,
        },
        episodes: r.get(13)?,
        unplayed: r.get(14)?,
        downloaded: r.get(15)?,
    })
}

const EP_COLS: &str = "e.id, e.show_id, e.guid, e.title, e.description, e.published, e.number, e.url, e.mime,
    e.duration_s, e.local_path, e.size, e.sha256, e.played, e.position, e.pinned";

fn episode_row(r: &Row) -> rusqlite::Result<Episode> {
    Ok(Episode {
        id: r.get(0)?,
        show_id: r.get(1)?,
        guid: r.get(2)?,
        title: r.get(3)?,
        description: r.get(4)?,
        published: r.get(5)?,
        number: r.get(6)?,
        url: r.get(7)?,
        mime: r.get(8)?,
        duration_s: r.get(9)?,
        local_path: r.get(10)?,
        size: r.get(11)?,
        sha256: r.get(12)?,
        played: r.get(13)?,
        position: r.get(14)?,
        pinned: r.get(15)?,
    })
}

/// A feed as parsed: the show and its episodes.
struct Parsed {
    title: String,
    author: Option<String>,
    description: Option<String>,
    image_url: Option<String>,
    link: Option<String>,
    episodes: Vec<ParsedEpisode>,
}

struct ParsedEpisode {
    guid: String,
    title: String,
    description: Option<String>,
    published: Option<i64>,
    number: Option<i64>,
    url: String,
    mime: Option<String>,
    length: Option<i64>,
    duration_s: Option<i64>,
}

fn parse_feed(bytes: &[u8]) -> Result<Parsed> {
    let feed = feed_rs::parser::parse(&*drop_empty_itunes(bytes)).map_err(|e| Error::Feed(e.to_string()))?;
    let text = |t: Option<feed_rs::model::Text>| t.map(|t| t.content.trim().to_string()).filter(|s| !s.is_empty());
    let mut episodes = vec![];
    for e in feed.entries {
        // The enclosure: the first media content with a URL, preferring audio.
        let contents: Vec<&feed_rs::model::MediaContent> = e.media.iter().flat_map(|m| m.content.iter()).collect();
        let audio = contents
            .iter()
            .find(|c| c.url.is_some() && c.content_type.as_ref().is_some_and(|t| t.ty() == "audio"))
            .or_else(|| contents.iter().find(|c| c.url.is_some()));
        let Some(audio) = audio else { continue };
        let title = text(e.title).unwrap_or_else(|| "Untitled episode".into());
        // feed-rs drops an item's iTunes block when it has no itunes:title/summary, so the title is a fallback.
        let number = e
            .media
            .iter()
            .find_map(|m| m.episode.as_ref())
            .map(|ep| ep.number as i64)
            .or_else(|| number_in_title(&title));
        let duration =
            e.media.iter().find_map(|m| m.duration).or(audio.duration).map(|d| d.as_secs() as i64).filter(|d| *d > 0);
        let url = audio.url.as_ref().unwrap().to_string();
        episodes.push(ParsedEpisode {
            guid: if e.id.is_empty() { url.clone() } else { e.id.clone() },
            title,
            description: text(e.summary).or_else(|| e.media.iter().find_map(|m| text(m.description.clone()))),
            published: e.published.or(e.updated).map(|d| d.timestamp().as_second()),
            number,
            mime: audio.content_type.as_ref().map(|t| t.to_string()),
            length: audio.size.map(|s| s as i64).filter(|s| *s > 0),
            url,
            duration_s: duration,
        });
    }
    Ok(Parsed {
        title: text(feed.title).unwrap_or_else(|| "Untitled podcast".into()),
        author: feed.authors.first().and_then(|a| a.name.clone()),
        description: text(feed.description),
        image_url: feed.logo.or(feed.icon).map(|i| i.uri),
        link: feed.links.first().map(|l| l.href.clone()),
        episodes,
    })
}

/// Drops empty iTunes elements (`<itunes:summary></itunes:summary>`, `<itunes:keywords/>`): feed-rs rejects the whole
/// feed over a single one ("missing text"), and they say nothing anyway. Elements with attributes stay.
fn drop_empty_itunes(xml: &[u8]) -> Cow<'_, [u8]> {
    const OPEN: &[u8] = b"<itunes:";
    let find = |from: usize| xml[from..].windows(OPEN.len()).position(|w| w == OPEN).map(|p| p + from);
    let spaces = |from: usize| from + xml[from..].iter().take_while(|b| b.is_ascii_whitespace()).count();
    let mut out: Option<Vec<u8>> = None;
    let mut copied = 0; // xml[..copied] is in `out` already (or needs no copy while `out` is None)
    let mut i = 0;
    while let Some(at) = find(i) {
        let name = at + OPEN.len();
        let name_end =
            name + xml[name..].iter().take_while(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_')).count();
        let tag_end = spaces(name_end);
        let end = if name_end == name {
            None
        } else if xml[tag_end..].starts_with(b"/>") {
            Some(tag_end + 2)
        } else if xml[tag_end..].starts_with(b">") {
            let close = [b"</itunes:", &xml[name..name_end], b">"].concat();
            let text_end = spaces(tag_end + 1);
            xml[text_end..].starts_with(&close).then(|| text_end + close.len())
        } else {
            None
        };
        match end {
            Some(end) => {
                out.get_or_insert_with(|| Vec::with_capacity(xml.len())).extend_from_slice(&xml[copied..at]);
                copied = end;
                i = end;
            }
            None => i = name,
        }
    }
    match out {
        None => Cow::Borrowed(xml),
        Some(mut out) => {
            out.extend_from_slice(&xml[copied..]);
            Cow::Owned(out)
        }
    }
}

/// Writes an episode's title, its show (as the album) and the show's author into its file's tags where they differ:
/// the Q2 lists an episode by its title tag and a show by its episodes' album, and feeds' files often carry a
/// production name ("WJ_12_01_26UPDATE") or nothing. An MP3 gets ID3v2.3, which the Q2's scanner reads, its other
/// frames (chapters among them) kept. Whether the file changed.
fn tag_episode(path: &Path, title: &str, show: &str, author: Option<&str>) -> Result<bool> {
    use lofty::config::{ParseOptions, WriteOptions};
    use lofty::prelude::*;

    fn apply(t: &mut impl Accessor, want: &[Option<String>; 3]) -> bool {
        let [title, album, artist] = want;
        let mut changed = false;
        if let Some(v) = title
            && t.title().as_deref() != Some(v)
        {
            t.set_title(v.clone());
            changed = true;
        }
        if let Some(v) = album
            && t.album().as_deref() != Some(v)
        {
            t.set_album(v.clone());
            changed = true;
        }
        if let Some(v) = artist
            && t.artist().as_deref() != Some(v)
        {
            t.set_artist(v.clone());
            changed = true;
        }
        changed
    }
    let err = |e: &dyn std::fmt::Display| Error::Audio(format!("tagging {}: {e}", path.display()));
    let text = |s: &str| Some(s.trim().to_string()).filter(|s| !s.is_empty());
    let want = [text(title), text(show), author.and_then(text)];
    let mp3 = path.extension().is_some_and(|e| e.eq_ignore_ascii_case("mp3"));
    if mp3 {
        let file = lofty::mpeg::MpegFile::read_from(
            &mut std::fs::File::open(path)?,
            ParseOptions::new().read_properties(false),
        )
        .map_err(|e| err(&e))?;
        let mut tag = file.id3v2().cloned().unwrap_or_default();
        if !apply(&mut tag, &want) {
            return Ok(false);
        }
        tag.save_to_path(path, WriteOptions::new().use_id3v23(true)).map_err(|e| err(&e))?;
    } else {
        let mut file = lofty::read_from_path(path).map_err(|e| err(&e))?;
        if file.primary_tag().is_none() {
            file.insert_tag(lofty::tag::Tag::new(file.primary_tag_type()));
        }
        let Some(tag) = file.primary_tag_mut() else { return Ok(false) };
        if !apply(tag, &want) {
            return Ok(false);
        }
        tag.save_to_path(path, WriteOptions::new()).map_err(|e| err(&e))?;
    }
    Ok(true)
}

/// An episode number at the start of a title: "Episode 41: …", "Ep. 41 …", "#41 …", "41. …", "41: …".
fn number_in_title(title: &str) -> Option<i64> {
    let t = title.trim_start();
    let lower = t.to_ascii_lowercase();
    let rest = ["episode", "ep.", "ep", "#"]
        .iter()
        .find_map(|p| lower.strip_prefix(p).map(|r| r.trim_start_matches([' ', '#'])))
        .map(|r| (r, true))
        .unwrap_or((&lower, false));
    let digits: String = rest.0.chars().take_while(char::is_ascii_digit).collect();
    let after = rest.0[digits.len()..].chars().next();
    let ok = !digits.is_empty() && (rest.1 || matches!(after, Some('.' | ':' | ')')));
    ok.then(|| digits.parse().ok()).flatten()
}

/// The file extension for an episode download: from the URL's path, else the MIME type, else `mp3`.
pub fn episode_extension(url: &str, mime: Option<&str>) -> String {
    let from_url = url
        .split(['?', '#'])
        .next()
        .and_then(|p| p.rsplit('/').next())
        .and_then(|name| name.rsplit_once('.'))
        .map(|(_, ext)| ext.to_ascii_lowercase())
        .filter(|e| matches!(e.as_str(), "mp3" | "m4a" | "mp4" | "aac" | "ogg" | "oga" | "opus" | "flac" | "wav"));
    from_url.unwrap_or_else(|| {
        match mime.unwrap_or("") {
            "audio/mp4" | "audio/x-m4a" | "audio/m4a" => "m4a",
            "audio/aac" | "audio/aacp" => "aac",
            "audio/ogg" => "ogg",
            "audio/opus" => "opus",
            "audio/flac" => "flac",
            _ => "mp3",
        }
        .into()
    })
}

/// How often a download reports its progress.
pub const PROGRESS_EVERY: Duration = Duration::from_millis(250);

/// Podcasts. Cheap to clone.
#[derive(Clone)]
pub struct Podcasts {
    db: Arc<Db>,
    dir: PathBuf,
    http: reqwest::Client,
}

impl Podcasts {
    /// `dir` is the app-managed folder downloads go to.
    pub fn new(db: Arc<Db>, dir: impl Into<PathBuf>) -> Podcasts {
        let http = reqwest::Client::builder()
            .user_agent(concat!("Q2-Tether/", env!("CARGO_PKG_VERSION")))
            .connect_timeout(Duration::from_secs(15))
            .build()
            .expect("HTTP client");
        Podcasts { db, dir: dir.into(), http }
    }

    /// The HTTP client feeds and episodes are fetched with (the player streams with it).
    pub fn http(&self) -> reqwest::Client {
        self.http.clone()
    }

    async fn fetch_feed(&self, url: &str) -> Result<Parsed> {
        let bytes = self.http.get(url).send().await?.error_for_status()?.bytes().await?;
        parse_feed(&bytes)
    }

    /// Subscribes to a feed (or returns the show if already subscribed).
    pub async fn subscribe(&self, feed_url: &str, rules: Option<Rules>) -> Result<Show> {
        let url = feed_url.trim();
        if let Some(id) = self.show_id(url)? {
            return self.show(id);
        }
        let parsed = self.fetch_feed(url).await?;
        let r = rules.unwrap_or_default();
        let id = {
            let c = self.db.conn();
            c.execute(
                "INSERT INTO shows (feed_url, title, author, description, image_url, link, subscribed, last_checked,
                 device_rule, device_n, played_rule, local_rule, local_days)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?7, ?8, ?9, ?10, ?11, ?12)",
                params![
                    url,
                    parsed.title,
                    parsed.author,
                    parsed.description,
                    parsed.image_url,
                    parsed.link,
                    now(),
                    enum_str(&r.device),
                    r.device_n,
                    enum_str(&r.played),
                    enum_str(&r.local),
                    r.local_days
                ],
            )?;
            c.last_insert_rowid()
        };
        self.store_episodes(id, &parsed)?;
        self.show(id)
    }

    fn show_id(&self, url: &str) -> Result<Option<i64>> {
        Ok(self.db.conn().query_row("SELECT id FROM shows WHERE feed_url = ?1", [url], |r| r.get(0)).optional()?)
    }

    /// Re-reads a show's feed; returns the new episodes' ids.
    pub async fn refresh(&self, show_id: i64) -> Result<Vec<i64>> {
        let url = self.show(show_id)?.feed_url;
        let parsed = self.fetch_feed(&url).await?;
        self.db.conn().execute(
            "UPDATE shows SET title = ?1, author = ?2, description = ?3, image_url = ?4, link = ?5, last_checked = ?6
             WHERE id = ?7",
            params![parsed.title, parsed.author, parsed.description, parsed.image_url, parsed.link, now(), show_id],
        )?;
        self.store_episodes(show_id, &parsed)
    }

    /// Refreshes every show; failures are returned per show and don't stop the others.
    pub async fn refresh_all(&self) -> Result<Vec<(i64, Result<Vec<i64>>)>> {
        let mut out = vec![];
        for s in self.shows()? {
            out.push((s.id, self.refresh(s.id).await));
        }
        Ok(out)
    }

    fn store_episodes(&self, show_id: i64, p: &Parsed) -> Result<Vec<i64>> {
        let mut c = self.db.conn();
        let tx = c.transaction()?;
        let mut new = vec![];
        for e in &p.episodes {
            let existing: Option<i64> = tx
                .query_row("SELECT id FROM episodes WHERE show_id = ?1 AND guid = ?2", params![show_id, e.guid], |r| {
                    r.get(0)
                })
                .optional()?;
            match existing {
                Some(id) => {
                    tx.execute(
                        "UPDATE episodes SET title = ?1, description = ?2, published = ?3, number = ?4, url = ?5,
                         mime = ?6, length = ?7, duration_s = ?8 WHERE id = ?9",
                        params![
                            e.title,
                            e.description,
                            e.published,
                            e.number,
                            e.url,
                            e.mime,
                            e.length,
                            e.duration_s,
                            id
                        ],
                    )?;
                }
                None => {
                    tx.execute(
                        "INSERT INTO episodes (show_id, guid, title, description, published, number, url, mime, length,
                         duration_s) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)",
                        params![
                            show_id,
                            e.guid,
                            e.title,
                            e.description,
                            e.published,
                            e.number,
                            e.url,
                            e.mime,
                            e.length,
                            e.duration_s
                        ],
                    )?;
                    new.push(tx.last_insert_rowid());
                }
            }
        }
        tx.commit()?;
        Ok(new)
    }

    pub fn shows(&self) -> Result<Vec<Show>> {
        let c = self.db.conn();
        let mut st = c.prepare(&format!("SELECT {SHOW_COLS} FROM shows s ORDER BY s.title COLLATE NOCASE"))?;
        let rows = st.query_map([], show_row)?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn show(&self, id: i64) -> Result<Show> {
        self.db
            .conn()
            .query_row(&format!("SELECT {SHOW_COLS} FROM shows s WHERE s.id = ?1"), [id], show_row)
            .optional()?
            .ok_or_else(|| Error::NotFound(format!("show {id}")))
    }

    /// A show's episodes, newest first.
    pub fn episodes(&self, show_id: i64) -> Result<Vec<Episode>> {
        let c = self.db.conn();
        let mut st = c.prepare(&format!(
            "SELECT {EP_COLS} FROM episodes e WHERE e.show_id = ?1 ORDER BY e.published DESC, e.id DESC"
        ))?;
        let rows = st.query_map([show_id], episode_row)?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn episode(&self, id: i64) -> Result<Episode> {
        self.db
            .conn()
            .query_row(&format!("SELECT {EP_COLS} FROM episodes e WHERE e.id = ?1"), [id], episode_row)
            .optional()?
            .ok_or_else(|| Error::NotFound(format!("episode {id}")))
    }

    pub fn set_rules(&self, show_id: i64, r: &Rules) -> Result<()> {
        self.db.conn().execute(
            "UPDATE shows SET device_rule = ?1, device_n = ?2, played_rule = ?3, local_rule = ?4, local_days = ?5
             WHERE id = ?6",
            params![enum_str(&r.device), r.device_n, enum_str(&r.played), enum_str(&r.local), r.local_days, show_id],
        )?;
        Ok(())
    }

    /// Unsubscribes; downloads are deleted. (What is on the Q2 leaves at the next sync.)
    pub fn unsubscribe(&self, show_id: i64) -> Result<()> {
        for e in self.episodes(show_id)? {
            if let Some(p) = e.local_path {
                let _ = std::fs::remove_file(p);
            }
        }
        let _ = std::fs::remove_dir(self.dir.join(show_id.to_string()));
        self.db.conn().execute("DELETE FROM shows WHERE id = ?1", [show_id])?;
        Ok(())
    }

    pub fn set_played(&self, episode_id: i64, played: bool) -> Result<()> {
        self.db.conn().execute(
            "UPDATE episodes SET played = ?1, played_at = CASE WHEN ?1 THEN ?2 ELSE NULL END WHERE id = ?3",
            params![played, now(), episode_id],
        )?;
        Ok(())
    }

    pub fn set_position(&self, episode_id: i64, seconds: f64) -> Result<()> {
        self.db.conn().execute("UPDATE episodes SET position = ?1 WHERE id = ?2", params![seconds, episode_id])?;
        Ok(())
    }

    /// 1 keeps an episode on the Q2, -1 keeps it off, 0 lets the rules decide.
    pub fn set_pinned(&self, episode_id: i64, pinned: i64) -> Result<()> {
        self.db
            .conn()
            .execute("UPDATE episodes SET pinned = ?1 WHERE id = ?2", params![pinned.signum(), episode_id])?;
        Ok(())
    }

    /// Downloads an episode (again, if the file is gone). `progress` gets (bytes so far, total if known): on the first
    /// chunk, then at most every [`PROGRESS_EVERY`], then once at the end (network chunks are a few KB, and a UI
    /// handed every one of them freezes).
    pub async fn download(
        &self,
        episode_id: i64,
        progress: &mut (dyn FnMut(u64, Option<u64>) + Send),
    ) -> Result<PathBuf> {
        let e = self.episode(episode_id)?;
        if let Some(p) = e.local_path.as_deref().map(PathBuf::from)
            && p.exists()
        {
            return Ok(p);
        }
        let dir = self.dir.join(e.show_id.to_string());
        tokio::fs::create_dir_all(&dir).await?;
        let path = dir.join(format!("{}.{}", e.id, episode_extension(&e.url, e.mime.as_deref())));
        let part = path.with_extension("part");
        let res = self.http.get(&e.url).send().await?.error_for_status()?;
        let total = res.content_length();
        let mut file = tokio::fs::File::create(&part).await?;
        let mut hash = Sha256::new();
        let mut done = 0u64;
        let mut reported: Option<Instant> = None;
        let mut stream = res.bytes_stream();
        while let Some(chunk) = stream.next().await {
            let chunk = chunk?;
            hash.update(&chunk);
            file.write_all(&chunk).await?;
            done += chunk.len() as u64;
            if reported.is_none_or(|t| t.elapsed() >= PROGRESS_EVERY) {
                reported = Some(Instant::now());
                progress(done, total);
            }
        }
        progress(done, total);
        file.sync_all().await?;
        drop(file);
        if done == 0 {
            let _ = tokio::fs::remove_file(&part).await;
            return Err(Error::Invalid(format!("episode {} downloaded empty", e.id)));
        }
        tokio::fs::rename(&part, &path).await?;
        self.db.conn().execute(
            "UPDATE episodes SET local_path = ?1, downloaded_at = ?2, size = ?3, sha256 = ?4 WHERE id = ?5",
            params![path.to_string_lossy(), now(), done as i64, hex::encode(hash.finalize()), e.id],
        )?;
        self.retag(&self.episode(e.id)?, &self.show(e.show_id)?);
        Ok(path)
    }

    /// Tags a downloaded episode with its feed's names ([`tag_episode`]) and, when that changed the file, records its
    /// new size and hash, so the sync replaces the Q2's copy. A file that can't be tagged keeps its tags.
    fn retag(&self, e: &Episode, show: &Show) {
        let Some(path) = e.local_path.as_deref().map(Path::new).filter(|p| p.exists()) else { return };
        let done = tag_episode(path, &e.title, &show.title, show.author.as_deref()).and_then(|changed| {
            if changed {
                let size = std::fs::metadata(path)?.len() as i64;
                let sha = crate::sha256_file(path)?;
                self.db
                    .conn()
                    .execute("UPDATE episodes SET size = ?1, sha256 = ?2 WHERE id = ?3", params![size, sha, e.id])?;
            }
            Ok(())
        });
        if let Err(err) = done {
            tracing::warn!("episode {}: {err}", e.id);
        }
    }

    /// Deletes an episode's download.
    pub fn delete_download(&self, episode_id: i64) -> Result<()> {
        let e = self.episode(episode_id)?;
        if let Some(p) = e.local_path {
            match std::fs::remove_file(&p) {
                Ok(()) => {}
                Err(err) if err.kind() == std::io::ErrorKind::NotFound => {}
                Err(err) => return Err(err.into()),
            }
        }
        self.db.conn().execute(
            "UPDATE episodes SET local_path = NULL, downloaded_at = NULL, size = NULL, sha256 = NULL WHERE id = ?1",
            [episode_id],
        )?;
        Ok(())
    }

    /// The episodes the rules want on the Q2. `on_device` is the set of episode ids the Q2 has now (for "keep").
    pub fn wanted_on_device(&self, on_device: &HashSet<i64>) -> Result<Vec<WantedEpisode>> {
        let mut out = vec![];
        for show in self.shows()? {
            let r = show.rules;
            let eps = self.episodes(show.id)?;
            let mut taken = HashSet::new();
            let mut want = |e: &Episode, reason: String, out: &mut Vec<WantedEpisode>| {
                if e.pinned >= 0 && taken.insert(e.id) {
                    out.push(WantedEpisode { episode: e.clone(), show: show.title.clone(), reason });
                }
            };
            let n = r.device_n as usize;
            match r.device {
                DeviceRule::LatestUnplayed => {
                    for e in eps.iter().filter(|e| !e.played).take(n) {
                        want(e, format!("Latest {n} unplayed"), &mut out);
                    }
                }
                DeviceRule::Latest => {
                    for e in eps.iter().take(n).filter(|e| !e.played || r.played == PlayedRule::Keep) {
                        want(e, format!("Latest {n}"), &mut out);
                    }
                }
                DeviceRule::AllDownloaded => {
                    for e in eps.iter().filter(|e| e.local_path.is_some()) {
                        if !e.played || r.played == PlayedRule::Keep {
                            want(e, "Downloaded".into(), &mut out);
                        }
                    }
                }
                DeviceRule::None => {}
            }
            for e in eps.iter().filter(|e| on_device.contains(&e.id)) {
                if e.pinned > 0 {
                    want(e, "Kept on the Q2".into(), &mut out);
                } else if e.played && r.played == PlayedRule::Keep && r.device != DeviceRule::None {
                    want(e, "Played, kept".into(), &mut out);
                }
            }
        }
        Ok(out)
    }

    /// Applies the "on this computer" rules: downloads `new_episodes` (what [`Podcasts::refresh`] found) for shows on
    /// `DownloadNew` and `DeleteAfterDays`, deletes downloads older than `local_days`, and for `StreamOnly` deletes
    /// downloads the Q2 neither holds (`on_device`) nor wants (`wanted`).
    pub async fn housekeeping(
        &self,
        new_episodes: &[i64],
        on_device: &HashSet<i64>,
        wanted: &HashSet<i64>,
    ) -> Result<Housekeeping> {
        let mut out = Housekeeping::default();
        for &id in new_episodes {
            let e = self.episode(id)?;
            let show = self.show(e.show_id)?;
            if show.rules.local != LocalRule::StreamOnly && e.local_path.is_none() {
                match self.download(id, &mut |_, _| {}).await {
                    Ok(_) => out.downloaded.push(id),
                    Err(err) => out.failed.push((id, err.to_string())),
                }
            }
        }
        let cutoff_for = |days: u32| now() - i64::from(days) * 86_400;
        for show in self.shows()? {
            for e in self.episodes(show.id)?.into_iter().filter(|e| e.local_path.is_some()) {
                let downloaded_at: Option<i64> =
                    self.db
                        .conn()
                        .query_row("SELECT downloaded_at FROM episodes WHERE id = ?1", [e.id], |r| r.get(0))?;
                let stale = match show.rules.local {
                    LocalRule::DownloadNew => false,
                    LocalRule::DeleteAfterDays => downloaded_at.is_some_and(|t| t < cutoff_for(show.rules.local_days)),
                    LocalRule::StreamOnly => !on_device.contains(&e.id) && !wanted.contains(&e.id),
                };
                if stale {
                    self.delete_download(e.id)?;
                    out.deleted.push(e.id);
                } else {
                    // Downloads from before episodes were tagged, and titles the feed has changed since.
                    self.retag(&e, &show);
                }
            }
        }
        Ok(out)
    }

    /// The download folder.
    pub fn dir(&self) -> &Path {
        &self.dir
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn numbers_in_titles() {
        assert_eq!(number_in_title("Episode 41: Building Quiet Machines"), Some(41));
        assert_eq!(number_in_title("Ep. 7 – Notes"), Some(7));
        assert_eq!(number_in_title("#120 The Long One"), Some(120));
        assert_eq!(number_in_title("12. Twelve"), Some(12));
        assert_eq!(number_in_title("1984 revisited"), None);
        assert_eq!(number_in_title("Epilogue"), None);
    }

    #[test]
    fn empty_itunes_elements() {
        // ZEIT's "Was jetzt?" has items like this; feed-rs fails the whole feed over them ("missing text").
        let feed = r#"<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>Show</title>
    <item>
      <guid>a</guid>
      <title>One</title>
      <enclosure url="https://x/1.mp3" length="100" type="audio/mpeg"/>
      <itunes:image href="https://x/1.jpg"/>
      <itunes:summary></itunes:summary>
      <itunes:subtitle>
      </itunes:subtitle>
      <itunes:keywords/>
    </item>
    <item>
      <guid>b</guid>
      <title>Two</title>
      <enclosure url="https://x/2.mp3" length="100" type="audio/mpeg"/>
      <itunes:summary>Said something</itunes:summary>
    </item>
  </channel>
</rss>"#;
        let p = parse_feed(feed.as_bytes()).unwrap();
        assert_eq!(p.episodes.len(), 2);
        assert_eq!(p.episodes[1].description.as_deref(), Some("Said something"));

        let kept = drop_empty_itunes(feed.as_bytes());
        let kept = std::str::from_utf8(&kept).unwrap();
        assert!(!kept.contains("itunes:summary></") && !kept.contains("itunes:subtitle") && !kept.contains("keywords"));
        assert!(kept.contains(r#"<itunes:image href="https://x/1.jpg"/>"#));
        assert!(kept.contains("<itunes:summary>Said something</itunes:summary>"));
        assert!(matches!(drop_empty_itunes(b"<rss/>"), Cow::Borrowed(_)));
    }

    #[test]
    fn tags_episodes() {
        use lofty::config::{ParseOptions, WriteOptions};
        use lofty::file::AudioFile;
        use lofty::id3::v2::{ChapterFrame, Frame, Id3v2Tag};
        use lofty::prelude::*;

        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("1.mp3");
        std::fs::copy(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/fixtures/tone.mp3"), &path).unwrap();
        // As ZEIT's come: a production name for a title, no album or artist, here a chapter too.
        let mut tag = Id3v2Tag::new();
        tag.set_title("WJ_12_01_26UPDATE".into());
        tag.insert(Frame::Chapter(ChapterFrame::new("ch0", 0..1000, u32::MAX..u32::MAX, Default::default())));
        tag.save_to_path(&path, WriteOptions::new()).unwrap();

        let title = "Regierungsbildung in Israel: Das Ende der Ära Netanjahu?";
        assert!(tag_episode(&path, title, "Was jetzt?", Some("DIE ZEIT")).unwrap());
        assert!(!tag_episode(&path, title, "Was jetzt?", Some("DIE ZEIT")).unwrap());
        assert_eq!(&std::fs::read(&path).unwrap()[..4], b"ID3\x03");
        let file =
            lofty::mpeg::MpegFile::read_from(&mut std::fs::File::open(&path).unwrap(), ParseOptions::new()).unwrap();
        let t = file.id3v2().unwrap();
        assert_eq!(t.title().as_deref(), Some(title));
        assert_eq!(t.album().as_deref(), Some("Was jetzt?"));
        assert_eq!(t.artist().as_deref(), Some("DIE ZEIT"));
        assert!(t.into_iter().any(|f| matches!(f, Frame::Chapter(c) if c.id == "ch0")));
        assert!(file.properties().duration().as_millis() > 0);
    }

    #[test]
    fn extensions() {
        assert_eq!(episode_extension("https://x/a/ep41.m4a?token=1", None), "m4a");
        assert_eq!(episode_extension("https://x/a/download", Some("audio/mpeg")), "mp3");
        assert_eq!(episode_extension("https://x/a/download", Some("audio/x-m4a")), "m4a");
        assert_eq!(episode_extension("https://x/v1.2/stream", Some("audio/ogg")), "ogg");
    }
}
