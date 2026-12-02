//! Playing an episode that isn't downloaded: its audio is fetched into a temporary file on a thread of its own, and
//! the decoder reads that file as it fills, waiting for bytes it hasn't got yet. Seeking works anywhere once the
//! server says how long the file is; a read past what has arrived waits for it. The file goes when the stream is
//! dropped (the next episode, a stop), and so does the download if it hasn't finished.

use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom};
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::time::Duration;

use futures_util::StreamExt;
use symphonia::core::io::MediaSource;

use crate::error::{Error, Result};

/// How long a read waits for bytes that haven't arrived (a stalled connection).
const STALL: Duration = Duration::from_secs(30);

#[derive(Default)]
struct Progress {
    /// Bytes written to the file so far.
    have: u64,
    /// The length the server gave; known once `started`.
    total: Option<u64>,
    started: bool,
    done: bool,
    error: Option<String>,
    /// The reader is gone: the download stops.
    dropped: bool,
}

struct Shared {
    progress: Mutex<Progress>,
    changed: Condvar,
}

impl Shared {
    fn update(&self, f: impl FnOnce(&mut Progress)) {
        f(&mut self.progress.lock().unwrap());
        self.changed.notify_all();
    }
}

/// An episode's audio, readable while it downloads.
pub struct Stream {
    shared: Arc<Shared>,
    file: File,
    path: PathBuf,
    pos: u64,
}

static NEXT: AtomicU64 = AtomicU64::new(0);

impl Stream {
    /// Starts fetching `url` with `http` and waits for the server's answer (its length, or why not).
    pub fn open(http: reqwest::Client, url: &str) -> Result<Stream> {
        let dir = std::env::temp_dir().join("q2-tether-stream");
        std::fs::create_dir_all(&dir)?;
        let n = NEXT.fetch_add(1, Ordering::Relaxed);
        let path = dir.join(format!("{}-{n}.part", std::process::id()));
        let mut out = File::create(&path)?;
        let file = File::open(&path)?;
        let shared = Arc::new(Shared { progress: Mutex::default(), changed: Condvar::new() });

        let (s, from) = (shared.clone(), url.to_string());
        std::thread::Builder::new().name("episode stream".into()).spawn(move || {
            let rt = match tokio::runtime::Builder::new_current_thread().enable_all().build() {
                Ok(rt) => rt,
                Err(e) => return s.update(|p| p.error = Some(e.to_string())),
            };
            let result = rt.block_on(async {
                let res = http.get(&from).send().await?.error_for_status()?;
                s.update(|p| {
                    p.total = res.content_length();
                    p.started = true;
                });
                let mut body = res.bytes_stream();
                while let Some(chunk) = body.next().await {
                    let chunk = chunk?;
                    std::io::Write::write_all(&mut out, &chunk)?;
                    let mut stop = false;
                    s.update(|p| {
                        p.have += chunk.len() as u64;
                        stop = p.dropped;
                    });
                    if stop {
                        break;
                    }
                }
                Ok::<(), Error>(())
            });
            s.update(|p| {
                p.started = true;
                p.done = true;
                if let Err(e) = result {
                    p.error = Some(e.to_string());
                }
            });
        })?;

        let mut p = shared.progress.lock().unwrap();
        while !p.started {
            let (q, wait) = shared.changed.wait_timeout(p, STALL).unwrap();
            p = q;
            if wait.timed_out() && !p.started {
                p.dropped = true;
                return Err(Error::Audio(format!("{url}: no answer")));
            }
        }
        if let Some(e) = p.error.clone().filter(|_| p.have == 0) {
            return Err(Error::Audio(format!("{url}: {e}")));
        }
        drop(p);
        Ok(Stream { shared, file, path, pos: 0 })
    }
}

impl Read for Stream {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        if buf.is_empty() {
            return Ok(0);
        }
        let mut p = self.shared.progress.lock().unwrap();
        while self.pos >= p.have && !p.done {
            let (q, wait) = self.shared.changed.wait_timeout(p, STALL).unwrap();
            p = q;
            if wait.timed_out() && self.pos >= p.have && !p.done {
                return Err(io::Error::new(io::ErrorKind::TimedOut, "the episode stopped arriving"));
            }
        }
        if self.pos >= p.have {
            return match &p.error {
                Some(e) => Err(io::Error::other(e.clone())),
                None => Ok(0),
            };
        }
        let n = buf.len().min((p.have - self.pos) as usize);
        drop(p);
        self.file.seek(SeekFrom::Start(self.pos))?;
        let n = self.file.read(&mut buf[..n])?;
        self.pos += n as u64;
        Ok(n)
    }
}

impl Seek for Stream {
    fn seek(&mut self, to: SeekFrom) -> io::Result<u64> {
        let total = self.shared.progress.lock().unwrap().total;
        let pos = match to {
            SeekFrom::Start(n) => Some(n),
            SeekFrom::Current(d) => self.pos.checked_add_signed(d),
            SeekFrom::End(d) => total.and_then(|t| t.checked_add_signed(d)),
        };
        self.pos = pos.ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "can't seek there"))?;
        Ok(self.pos)
    }
}

impl MediaSource for Stream {
    fn is_seekable(&self) -> bool {
        self.byte_len().is_some()
    }

    fn byte_len(&self) -> Option<u64> {
        self.shared.progress.lock().unwrap().total
    }
}

impl Drop for Stream {
    fn drop(&mut self) {
        self.shared.update(|p| p.dropped = true);
        let _ = std::fs::remove_file(&self.path);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::net::TcpListener;

    /// A one-shot HTTP server answering `body` in two halves, the second after `gap`.
    fn serve(body: Vec<u8>, gap: Duration) -> String {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = l.local_addr().unwrap();
        std::thread::spawn(move || {
            let (mut c, _) = l.accept().unwrap();
            let mut req = [0u8; 1024];
            let _ = c.read(&mut req);
            let head = format!("HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", body.len());
            c.write_all(head.as_bytes()).unwrap();
            let half = body.len() / 2;
            c.write_all(&body[..half]).unwrap();
            c.flush().unwrap();
            std::thread::sleep(gap);
            c.write_all(&body[half..]).unwrap();
        });
        format!("http://{addr}/episode.mp3")
    }

    #[test]
    fn reads_wait_for_the_download_and_seeks_go_anywhere() {
        let body: Vec<u8> = (0..200_000u32).map(|i| (i % 251) as u8).collect();
        let url = serve(body.clone(), Duration::from_millis(300));
        let mut s = Stream::open(reqwest::Client::new(), &url).unwrap();
        assert_eq!(s.byte_len(), Some(body.len() as u64));
        assert!(s.is_seekable());
        // past what has arrived: waits for the second half
        s.seek(SeekFrom::End(-10)).unwrap();
        let mut tail = [0u8; 10];
        s.read_exact(&mut tail).unwrap();
        assert_eq!(&tail, &body[body.len() - 10..]);
        assert_eq!(s.read(&mut tail).unwrap(), 0);
        s.seek(SeekFrom::Start(0)).unwrap();
        let mut all = vec![];
        s.read_to_end(&mut all).unwrap();
        assert_eq!(all, body);
        let path = s.path.clone();
        drop(s);
        assert!(!path.exists());
    }

    #[test]
    fn an_error_answer_fails_the_open() {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = l.local_addr().unwrap();
        std::thread::spawn(move || {
            let (mut c, _) = l.accept().unwrap();
            let _ = c.read(&mut [0u8; 1024]);
            c.write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").unwrap();
        });
        assert!(Stream::open(reqwest::Client::new(), &format!("http://{addr}/gone.mp3")).is_err());
    }
}
