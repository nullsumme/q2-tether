//! The HTTP side of the link: open calls (`hello`, pairing) and a [`DeviceClient`] for a paired Q2 that signs
//! every request, uploads in resumable 8 MB chunks and retries what a dropped connection broke.

use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use percent_encoding::{AsciiSet, NON_ALPHANUMERIC, utf8_percent_encode};
use reqwest::{Method, StatusCode};
use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::{Value, json};
use tokio::io::{AsyncReadExt, AsyncSeekExt};

use super::error::{DeviceError, ErrorCode, Result};
use super::sign::signature;
use super::store::{DeviceStore, PairedDevice};
use super::types::*;

/// The size of one upload request.
pub const CHUNK: u64 = 8 * 1024 * 1024;
/// How often a broken upload is resumed before giving up.
const RETRIES: u32 = 5;
/// How often a commit waits out `409 busy`.
const BUSY_RETRIES: u32 = 10;

/// Query values: everything but unreserved characters is escaped, so the signed string is exactly what is sent.
const QUERY: &AsciiSet = &NON_ALPHANUMERIC.remove(b'-').remove(b'.').remove(b'_').remove(b'~');

/// Escapes a query value (for example a card path).
pub fn encode_query(value: &str) -> String {
    utf8_percent_encode(value, QUERY).to_string()
}

/// The default link port.
pub const DEFAULT_PORT: u16 = 7474;

/// Normalises what the user typed (`host`, `host:port`, `[v6]:port`) to `host:port`.
pub fn normalize_host(input: &str) -> String {
    let s = input.trim().trim_start_matches("http://").trim_end_matches('/').trim_end_matches(':');
    if s.parse::<std::net::SocketAddr>().is_ok() {
        return s.to_string();
    }
    if s.parse::<std::net::Ipv6Addr>().is_ok() {
        return format!("[{s}]:{DEFAULT_PORT}");
    }
    match s.rsplit_once(':') {
        Some((h, p)) if !h.contains(':') && p.parse::<u16>().is_ok() => s.to_string(),
        _ => format!("{s}:{DEFAULT_PORT}"),
    }
}

fn http() -> reqwest::Client {
    reqwest::Client::builder()
        .connect_timeout(Duration::from_secs(5))
        .timeout(Duration::from_secs(120))
        .no_proxy()
        .build()
        .expect("HTTP client")
}

/// Turns a non-success answer into [`DeviceError::Remote`].
async fn check(res: reqwest::Response) -> Result<reqwest::Response> {
    let status = res.status();
    if status.is_success() || status == StatusCode::NOT_MODIFIED {
        return Ok(res);
    }
    let retry_after = res.headers().get("Retry-After").and_then(|v| v.to_str().ok()).and_then(|v| v.parse().ok());
    let body: Value = res.json().await.unwrap_or(Value::Null);
    Err(DeviceError::Remote {
        status: status.as_u16(),
        code: body["error"].as_str().map(ErrorCode::parse).unwrap_or(ErrorCode::Other(status.to_string())),
        message: body["message"].as_str().unwrap_or_default().to_string(),
        offset: body["offset"].as_u64(),
        seq: body["seq"].as_u64(),
        retry_after,
    })
}

async fn json_body<T: DeserializeOwned>(res: reqwest::Response) -> Result<T> {
    let bytes = res.bytes().await?;
    serde_json::from_slice(&bytes)
        .map_err(|e| DeviceError::Protocol(format!("{e}: {}", String::from_utf8_lossy(&bytes))))
}

fn check_version(tether: u32) -> Result<()> {
    match tether {
        v if v > PROTOCOL_VERSION => Err(DeviceError::DesktopTooOld { device: v }),
        v if v < PROTOCOL_OLDEST => Err(DeviceError::FirmwareTooOld { device: v }),
        _ => Ok(()),
    }
}

/// `GET /v1/hello` without a signature, and the version check.
pub async fn hello(host: &str) -> Result<Hello> {
    let res = check(http().get(format!("http://{}/v1/hello", normalize_host(host))).send().await?).await?;
    let hello: Hello = json_body(res).await?;
    check_version(hello.tether)?;
    Ok(hello)
}

/// A pairing the Q2 is showing a code for.
#[derive(Clone, Debug)]
pub struct PendingPairing {
    pub host: String,
    pub pairing: String,
    pub expires_in: u64,
    pub hello: Hello,
}

/// Step 1 of pairing: asks the Q2 at `host` to show a code.
pub async fn pair_start(store: &DeviceStore, host: &str, client_name: &str) -> Result<PendingPairing> {
    let host = normalize_host(host);
    let hello = hello(&host).await?;
    let body = json!({"client_id": store.client_id(), "client_name": client_name});
    let res = check(http().post(format!("http://{host}/v1/pair/start")).json(&body).send().await?).await?;
    #[derive(Deserialize)]
    struct Started {
        pairing: String,
        expires_in: u64,
    }
    let s: Started = json_body(res).await?;
    Ok(PendingPairing { host, pairing: s.pairing, expires_in: s.expires_in, hello })
}

/// Step 3 of pairing: sends the code the user typed; on success the device is saved in `store`.
/// A wrong code is `Remote { code: BadCode }`; the fifth is `PairingLocked`.
pub async fn pair_finish(store: &DeviceStore, pending: &PendingPairing, code: &str) -> Result<PairedDevice> {
    let code: String = code.chars().filter(char::is_ascii_digit).collect();
    let body = json!({"pairing": pending.pairing, "client_id": store.client_id(), "code": code});
    let res = check(http().post(format!("http://{}/v1/pair/finish", pending.host)).json(&body).send().await?).await?;
    #[derive(Deserialize)]
    struct Finished {
        device_id: String,
        token: String,
    }
    let f: Finished = json_body(res).await?;
    if f.token.len() != 64 || hex::decode(&f.token).is_err() {
        return Err(DeviceError::Protocol("pairing token is not 64 hex characters".into()));
    }
    let device = PairedDevice {
        device_id: f.device_id,
        name: pending.hello.name.clone(),
        token: f.token,
        seq: 0,
        host: pending.host.clone(),
        paired_at: chrono::Utc::now().timestamp(),
    };
    store.put(device.clone())?;
    Ok(device)
}

/// A file to upload.
#[derive(Clone, Debug)]
pub struct UploadRequest<'a> {
    pub local: &'a Path,
    /// The card path.
    pub path: &'a str,
    pub size: u64,
    pub sha256: &'a str,
    pub kind: Kind,
    /// This file's place in the sync (item, of), for the Q2's "Syncing · 3 of 12".
    pub progress: Option<(usize, usize)>,
}

/// A finished upload.
#[derive(Clone, Debug, PartialEq, Eq, Deserialize)]
pub struct Uploaded {
    pub path: String,
    pub generation: u64,
}

enum Put {
    Partial(u64),
    Done(Uploaded),
}

/// A paired Q2. Signed requests go out one at a time (the seq must reach the Q2 in order).
pub struct DeviceClient {
    http: reqwest::Client,
    store: Arc<DeviceStore>,
    device_id: String,
    host: String,
    client_id: String,
    token: String,
    serial: tokio::sync::Mutex<()>,
}

impl DeviceClient {
    /// A client for a paired device at its last known address.
    pub fn new(store: Arc<DeviceStore>, device_id: &str) -> Result<DeviceClient> {
        let dev = store.get(device_id).ok_or_else(|| DeviceError::NotPaired(device_id.into()))?;
        Ok(DeviceClient {
            http: http(),
            client_id: store.client_id(),
            store,
            device_id: dev.device_id,
            host: dev.host,
            token: dev.token,
            serial: tokio::sync::Mutex::new(()),
        })
    }

    /// The same, at a new address (found by discovery, typed by the user); the address is remembered.
    pub fn at(store: Arc<DeviceStore>, device_id: &str, host: &str) -> Result<DeviceClient> {
        let host = normalize_host(host);
        store.modify(device_id, |d| d.host = host.clone())?;
        Self::new(store, device_id)
    }

    pub fn device_id(&self) -> &str {
        &self.device_id
    }

    pub fn host(&self) -> &str {
        &self.host
    }

    /// The store this client takes its token and seq from.
    pub fn store(&self) -> &Arc<DeviceStore> {
        &self.store
    }

    /// Sends a signed request. A `401 stale` (a seq lost in a crash) moves the seq past the Q2's and tries once more.
    async fn signed(
        &self,
        method: Method,
        path_and_query: &str,
        body: Vec<u8>,
        headers: &[(&str, String)],
    ) -> Result<reqwest::Response> {
        let _one_at_a_time = self.serial.lock().await;
        let mut resynced = false;
        loop {
            let seq = self.store.next_seq(&self.device_id)?;
            let sig = signature(&self.token, method.as_str(), path_and_query, seq, &body);
            let mut req = self
                .http
                .request(method.clone(), format!("http://{}{}", self.host, path_and_query))
                .header("X-Tether-Client", &self.client_id)
                .header("X-Tether-Seq", seq.to_string())
                .header("X-Tether-Sig", sig);
            for (k, v) in headers {
                req = req.header(*k, v);
            }
            if !body.is_empty() && !headers.iter().any(|(k, _)| k.eq_ignore_ascii_case("Content-Range")) {
                req = req.header("Content-Type", "application/json");
            }
            match check(req.body(body.clone()).send().await?).await {
                Err(DeviceError::Remote { code: ErrorCode::Stale, seq: Some(last), .. }) if !resynced => {
                    self.store.modify(&self.device_id, |d| d.seq = d.seq.max(last))?;
                    resynced = true;
                }
                other => return other,
            }
        }
    }

    async fn get_json<T: DeserializeOwned>(&self, path: &str) -> Result<T> {
        json_body(self.signed(Method::GET, path, vec![], &[]).await?).await
    }

    async fn post_json<T: DeserializeOwned>(&self, path: &str, body: &Value) -> Result<T> {
        json_body(self.signed(Method::POST, path, body.to_string().into_bytes(), &[]).await?).await
    }

    /// Signed `hello`: `paired` tells whether the Q2 still knows this desktop.
    pub async fn hello(&self) -> Result<Hello> {
        let hello: Hello = self.get_json("/v1/hello").await?;
        check_version(hello.tether)?;
        if hello.device_id != self.device_id {
            return Err(DeviceError::Protocol(format!("expected Q2 {}, found {}", self.device_id, hello.device_id)));
        }
        Ok(hello)
    }

    pub async fn status(&self) -> Result<Status> {
        self.get_json("/v1/status").await
    }

    /// The manifest; `None` when `if_generation` is still current.
    pub async fn manifest(&self, if_generation: Option<u64>) -> Result<Option<Manifest>> {
        let path = match if_generation {
            Some(g) => format!("/v1/manifest?if_generation={g}"),
            None => "/v1/manifest".into(),
        };
        let res = self.signed(Method::GET, &path, vec![], &[]).await?;
        if res.status() == StatusCode::NOT_MODIFIED {
            return Ok(None);
        }
        json_body(res).await.map(Some)
    }

    /// `POST /v1/uploads`: announces a file; returns how much of it the Q2 already has.
    pub async fn upload_start(&self, req: &UploadRequest<'_>) -> Result<u64> {
        #[derive(Deserialize)]
        struct Started {
            offset: u64,
        }
        let mut body = json!({"path": req.path, "size": req.size, "sha256": req.sha256, "kind": req.kind});
        if let Some((item, of)) = req.progress {
            body["progress"] = json!({"item": item, "of": of});
        }
        Ok(self.post_json::<Started>("/v1/uploads", &body).await?.offset)
    }

    /// One chunk at `offset`; an empty chunk asks the Q2 to check and place a part that is already complete.
    async fn upload_put(&self, sha: &str, offset: u64, size: u64, bytes: Vec<u8>) -> Result<Put> {
        let end = offset + bytes.len() as u64;
        let range =
            if bytes.is_empty() { format!("bytes */{size}") } else { format!("bytes {offset}-{}/{size}", end - 1) };
        let res = self
            .signed(
                Method::PUT,
                &format!("/v1/uploads/{sha}"),
                bytes,
                &[("Content-Range", range), ("Content-Type", "application/octet-stream".into())],
            )
            .await?;
        if res.status() == StatusCode::CREATED {
            return Ok(Put::Done(json_body(res).await?));
        }
        let v: Value = json_body(res).await?;
        Ok(Put::Partial(v["offset"].as_u64().unwrap_or(end)))
    }

    /// `DELETE /v1/uploads/<sha256>`: drops a part.
    pub async fn upload_drop(&self, sha: &str) -> Result<()> {
        self.signed(Method::DELETE, &format!("/v1/uploads/{sha}"), vec![], &[]).await?;
        Ok(())
    }

    /// Uploads a file, resuming from what the Q2 has and retrying broken chunks. `progress` gets the bytes the Q2
    /// holds after each chunk; `cancel` stops between chunks (the part stays for a later resume).
    pub async fn upload(
        &self,
        req: &UploadRequest<'_>,
        progress: &mut (dyn FnMut(u64) + Send),
        cancel: Option<&AtomicBool>,
    ) -> Result<Uploaded> {
        if req.size == 0 {
            return Err(DeviceError::EmptyFile(req.path.into()));
        }
        let mut file = tokio::fs::File::open(req.local).await?;
        let mut failures = 0;
        'announce: loop {
            let mut offset = match self.upload_start(req).await {
                Ok(o) => o,
                Err(e) if e.is_transient() && failures < RETRIES => {
                    failures += 1;
                    backoff(failures).await;
                    continue;
                }
                Err(e) => return Err(e),
            };
            if offset > req.size {
                self.upload_drop(req.sha256).await?;
                continue;
            }
            progress(offset);
            loop {
                if cancel.is_some_and(|c| c.load(Ordering::Relaxed)) {
                    return Err(DeviceError::Cancelled);
                }
                // Nothing left to send (the part is complete from an earlier try): an empty PUT finishes it.
                let n = CHUNK.min(req.size - offset);
                let mut buf = vec![0u8; n as usize];
                if n > 0 {
                    file.seek(std::io::SeekFrom::Start(offset)).await?;
                    file.read_exact(&mut buf).await?;
                }
                match self.upload_put(req.sha256, offset, req.size, buf).await {
                    Ok(Put::Done(done)) => {
                        progress(req.size);
                        return Ok(done);
                    }
                    Ok(Put::Partial(o)) => {
                        offset = o;
                        failures = 0;
                        progress(offset);
                    }
                    Err(DeviceError::Remote { code: ErrorCode::BadRange, offset: Some(o), .. }) if o <= req.size => {
                        offset = o;
                    }
                    Err(e) if e.is_transient() && failures < RETRIES => {
                        failures += 1;
                        tracing::warn!("upload of {} broke ({e}); resuming", req.path);
                        backoff(failures).await;
                        continue 'announce;
                    }
                    Err(e) => return Err(e),
                }
            }
        }
    }

    /// Deletes a managed file; returns the new manifest generation. `403 not_managed` for anything else.
    pub async fn delete_file(&self, path: &str) -> Result<u64> {
        #[derive(Deserialize)]
        struct Deleted {
            generation: u64,
        }
        let res = self.signed(Method::DELETE, &format!("/v1/files?path={}", encode_query(path)), vec![], &[]).await?;
        Ok(json_body::<Deleted>(res).await?.generation)
    }

    /// Tells the Q2 a batch is complete, waiting out `409 busy` (its `Retry-After`, at most 30 s a time).
    /// `POST /v1/commit`: true when the Q2's library took it now, false when the Q2 holds it until it may change its
    /// library (nothing playing, back on Home).
    pub async fn commit(&self, added: &[String], removed: &[String]) -> Result<bool> {
        let body = json!({"added": added, "removed": removed});
        let mut tries = 0;
        loop {
            match self.post_json::<Value>("/v1/commit", &body).await {
                Err(DeviceError::Remote { code: ErrorCode::Busy, retry_after, .. }) if tries < BUSY_RETRIES => {
                    tries += 1;
                    tokio::time::sleep(Duration::from_secs(retry_after.unwrap_or(5).clamp(1, 30))).await;
                }
                other => return other.map(|v| v.get("library").and_then(Value::as_str) != Some("pending")),
            }
        }
    }

    /// `GET /v1/firmware`: the installed version, the card's `update.tar` and where an install stands.
    pub async fn firmware(&self) -> Result<FirmwareState> {
        self.get_json("/v1/firmware").await
    }

    /// `POST /v1/firmware/install`: asks the Q2 to install the card's `update.tar` (whose hash is `sha256`). The Q2
    /// then shows its confirmation; `409 busy` (a commit being applied) is waited out as for a commit.
    pub async fn firmware_install(&self, sha256: &str) -> Result<InstallState> {
        #[derive(Deserialize)]
        struct Asked {
            #[serde(default)]
            install: InstallState,
        }
        let body = json!({"sha256": sha256});
        let mut tries = 0;
        loop {
            match self.post_json::<Asked>("/v1/firmware/install", &body).await {
                Err(DeviceError::Remote { code: ErrorCode::Busy, retry_after, .. }) if tries < BUSY_RETRIES => {
                    tries += 1;
                    tokio::time::sleep(Duration::from_secs(retry_after.unwrap_or(5).clamp(1, 30))).await;
                }
                other => return other.map(|a| a.install),
            }
        }
    }

    /// Journal events after `after`.
    pub async fn journal(&self, after: u64) -> Result<JournalPage> {
        self.get_json(&format!("/v1/journal?after={after}")).await
    }

    /// Lets the Q2 forget events up to `upto`.
    pub async fn journal_ack(&self, upto: u64) -> Result<()> {
        self.post_json::<Value>("/v1/journal/ack", &json!({"upto": upto})).await.map(|_| ())
    }

    /// Unpairs on the Q2 and forgets the device here. A Q2 that already forgot us (`unpaired`) is fine.
    pub async fn forget(&self) -> Result<()> {
        match self.signed(Method::DELETE, "/v1/pair", vec![], &[]).await {
            Ok(_) | Err(DeviceError::Remote { code: ErrorCode::Unpaired, .. }) => {}
            Err(e) => return Err(e),
        }
        self.store.remove(&self.device_id)
    }
}

async fn backoff(failures: u32) {
    tokio::time::sleep(Duration::from_millis(250 * 2u64.pow(failures.min(5)))).await;
}
