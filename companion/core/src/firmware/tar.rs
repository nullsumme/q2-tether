//! Checking an `update.tar` in one pass over the file: the tar headers, an MD5 of each payload and the SHA-256 of
//! the whole file are taken as the bytes go by, so a 50 MB update is read once and never held in memory.

use std::collections::HashMap;
use std::io::Read;
use std::path::Path;

use md5::{Digest as _, Md5};
use sha2::Sha256;

use super::{FirmwareError, FirmwareFile, Flavor};

const INFO: &str = "firmware_v20.info";
const DIR: &str = "recovery-update";
const KERNEL: &str = "recovery-update/xImage";
const ROOTFS: &str = "recovery-update/rootfs.squashfs";
const MODEL: &str = "Shanling Q2";
/// `firmware_v20.info` is four short lines; anything bigger isn't one.
const INFO_MAX: u64 = 4096;

fn bad(why: impl std::fmt::Display) -> FirmwareError {
    FirmwareError::BadFile(format!("This isn't a Q2 firmware update: {why}."))
}

/// Everything read goes through the whole file's SHA-256.
struct Hashing<R> {
    inner: R,
    sha: Sha256,
}

impl<R: Read> Hashing<R> {
    /// Fills `buf`; false at a clean end of file before the first byte.
    fn block(&mut self, buf: &mut [u8]) -> Result<bool, FirmwareError> {
        let mut got = 0;
        while got < buf.len() {
            let n = self.inner.read(&mut buf[got..])?;
            if n == 0 {
                if got == 0 {
                    return Ok(false);
                }
                return Err(bad("the file ends early (a broken download?)"));
            }
            sha2::Digest::update(&mut self.sha, &buf[got..got + n]);
            got += n;
        }
        Ok(true)
    }

    /// Reads `len` bytes, giving them to `f` in pieces.
    fn take(&mut self, mut len: u64, mut f: impl FnMut(&[u8])) -> Result<(), FirmwareError> {
        let mut buf = vec![0u8; 1 << 20];
        while len > 0 {
            let n = len.min(buf.len() as u64) as usize;
            if !self.block(&mut buf[..n])? {
                return Err(bad("the file ends early (a broken download?)"));
            }
            f(&buf[..n]);
            len -= n as u64;
        }
        Ok(())
    }

    fn rest(&mut self) -> Result<(), FirmwareError> {
        let mut buf = vec![0u8; 1 << 16];
        loop {
            let n = self.inner.read(&mut buf)?;
            if n == 0 {
                return Ok(());
            }
            sha2::Digest::update(&mut self.sha, &buf[..n]);
        }
    }
}

/// A NUL-terminated header field.
fn field(b: &[u8]) -> &[u8] {
    &b[..b.iter().position(|&c| c == 0).unwrap_or(b.len())]
}

/// A numeric header field: octal text, or GNU's base-256 when the high bit is set.
fn number(b: &[u8]) -> Option<u64> {
    if b.first().is_some_and(|c| c & 0x80 != 0) {
        return b[1..].iter().try_fold(u64::from(b[0] & 0x7f), |n, &c| n.checked_mul(256)?.checked_add(c.into()));
    }
    let s = std::str::from_utf8(field(b)).ok()?.trim();
    if s.is_empty() {
        return Some(0);
    }
    u64::from_str_radix(s, 8).ok()
}

/// "./a/b/" → "a/b".
fn clean(name: &str) -> String {
    name.trim_start_matches("./").trim_end_matches('/').to_string()
}

struct Member {
    name: String,
    dir: bool,
    md5: Option<String>,
}

/// Checks `path` as the protocol's Firmware section says: exactly `firmware_v20.info` (first), `recovery-update/`,
/// its `xImage` and `rootfs.squashfs`; the model `Shanling Q2`; both MD5s; a five-character version.
pub fn check(path: &Path) -> Result<FirmwareFile, FirmwareError> {
    let file = std::fs::File::open(path)?;
    let size = file.metadata()?.len();
    let mut r = Hashing { inner: std::io::BufReader::with_capacity(1 << 20, file), sha: Sha256::new() };
    let mut members: Vec<Member> = vec![];
    let mut info: Option<Vec<u8>> = None;
    let mut long_name: Option<String> = None;
    let mut header = [0u8; 512];
    let mut ended = false;
    while r.block(&mut header)? {
        if header.iter().all(|&b| b == 0) {
            ended = true;
            break;
        }
        let stored = number(&header[148..156]).ok_or_else(|| bad("it isn't a tar archive"))?;
        let sum: u64 =
            header.iter().enumerate().map(|(i, &b)| if (148..156).contains(&i) { 32 } else { u64::from(b) }).sum();
        if stored != sum {
            return Err(bad(if members.is_empty() { "it isn't a tar archive" } else { "the archive is damaged" }));
        }
        let len = number(&header[124..136]).ok_or_else(|| bad("the archive is damaged"))?;
        let padded = len.div_ceil(512) * 512;
        let kind = header[156];
        let mut name = String::from_utf8_lossy(field(&header[0..100])).into_owned();
        if &header[257..262] == b"ustar" {
            let prefix = String::from_utf8_lossy(field(&header[345..500])).into_owned();
            if !prefix.is_empty() {
                name = format!("{prefix}/{name}");
            }
        }
        match kind {
            // GNU long name, pax headers: the name of the next member (or nothing this check needs).
            b'L' | b'x' | b'g' => {
                if len > 64 * 1024 {
                    return Err(bad("the archive is damaged"));
                }
                let mut data = Vec::with_capacity(len as usize);
                r.take(padded, |b| data.extend_from_slice(b))?;
                data.truncate(len as usize);
                if kind == b'L' {
                    long_name = Some(String::from_utf8_lossy(field(&data)).into_owned());
                } else if kind == b'x' {
                    let text = String::from_utf8_lossy(&data);
                    if let Some(p) =
                        text.lines().find_map(|l| l.split_once(' ').and_then(|(_, kv)| kv.strip_prefix("path=")))
                    {
                        long_name = Some(p.to_string());
                    }
                }
                continue;
            }
            _ => {}
        }
        let name = clean(&long_name.take().unwrap_or(name));
        let dir = kind == b'5';
        if !dir && kind != b'0' && kind != 0 {
            return Err(bad(format_args!("{name} isn't a plain file")));
        }
        let mut md5 = None;
        if dir {
            r.take(padded, |_| {})?;
        } else if name == INFO && members.is_empty() {
            if len > INFO_MAX {
                return Err(bad("its firmware_v20.info is too big"));
            }
            let mut data = Vec::new();
            r.take(padded, |b| data.extend_from_slice(b))?;
            data.truncate(len as usize);
            info = Some(data);
        } else {
            let mut h = Md5::new();
            let mut left = len;
            r.take(padded, |b| {
                let n = left.min(b.len() as u64) as usize;
                h.update(&b[..n]);
                left -= n as u64;
            })?;
            md5 = Some(hex::encode(h.finalize()));
        }
        members.push(Member { name, dir, md5 });
    }
    if !ended && members.is_empty() {
        return Err(bad("the file is empty"));
    }
    r.rest()?;

    let names: Vec<&str> = members.iter().map(|m| m.name.as_str()).collect();
    let mut sorted = names.clone();
    sorted.sort_unstable();
    let want = [INFO, DIR, ROOTFS, KERNEL];
    if sorted != want || members.iter().any(|m| m.dir != (m.name == DIR)) {
        let shown = if names.len() > 6 {
            format!("{} and {} more", names[..6].join(", "), names.len() - 6)
        } else {
            names.join(", ")
        };
        return Err(bad(format_args!(
            "it holds {}, not just firmware_v20.info and recovery-update/ with xImage and rootfs.squashfs",
            if shown.is_empty() { "nothing".to_string() } else { shown }
        )));
    }
    let Some(info) = info else {
        return Err(bad("firmware_v20.info isn't its first file"));
    };
    let text = String::from_utf8(info).map_err(|_| bad("its firmware_v20.info isn't text"))?;
    let lines: Vec<&str> = text.lines().map(|l| l.trim_end_matches('\r')).filter(|l| !l.trim().is_empty()).collect();
    if lines.len() != 4 {
        return Err(bad("its firmware_v20.info doesn't have the four lines an update has"));
    }
    if lines[0].trim() != MODEL {
        return Err(FirmwareError::BadFile(format!(
            "This firmware is for “{}”, not for a Shanling Q2.",
            lines[0].trim()
        )));
    }
    let version = lines[1].trim().to_string();
    if version.chars().count() != 5 {
        return Err(bad(format_args!("its version “{version}” isn't five characters")));
    }
    let listed: HashMap<&str, String> = lines[2..]
        .iter()
        .filter_map(|l| {
            let mut it = l.split_whitespace();
            let (md5, name) = (it.next()?, it.next()?);
            it.next().is_none().then(|| (name.trim_start_matches("./"), md5.to_ascii_lowercase()))
        })
        .collect();
    for want in [KERNEL, ROOTFS] {
        let Some(expected) = listed.get(want) else {
            return Err(bad(format_args!("its firmware_v20.info has no MD5 for {want}")));
        };
        let got = members.iter().find(|m| m.name == want).and_then(|m| m.md5.as_deref());
        if got != Some(expected.as_str()) {
            return Err(FirmwareError::BadFile(format!(
                "This update is damaged: {want} doesn't match its MD5 in firmware_v20.info."
            )));
        }
    }
    Ok(FirmwareFile {
        path: path.to_path_buf(),
        size,
        sha256: hex::encode(sha2::Digest::finalize(r.sha)),
        flavor: Flavor::of(&version),
        version,
    })
}
