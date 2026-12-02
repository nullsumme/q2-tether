//! A fake Q2: the Q2 side of the Tether link protocol (`protocol.md`), in process, over a folder that stands in
//! for the card.
//!
//! It is written from the protocol document alone and shares no code with `tether-core`, so the desktop's client is
//! tested against an independent reading of the contract. It keeps its state where the real helper does: the
//! manifest, journal mirror and upload parts under `<card>/.tether/`, the paired clients in `<data>/clients.json`.
//!
//! Besides the protocol it has test hooks: [`FakeQ2::pairing_code`] (what the Q2 shows on its screen),
//! [`FakeQ2::push_event`] (something happening on the player), [`FakeQ2::set_library_busy`],
//! [`FakeQ2::interrupt_next_upload_after`], [`FakeQ2::set_battery`] and [`FakeQ2::answer_firmware`] (OK or Cancel
//! on the Q2's update confirmation). The standalone binary offers the pairing code, journal events and the
//! firmware answer over HTTP as `GET /_fake/pairing`, `POST /_fake/journal` and `POST /_fake/firmware`
//! (`{"answer": "ok" | "cancel"}`), so a UI can be developed without a device.
//!
//! A firmware install that gets its OK "flashes": the link goes away (connections close, nothing listens, discovery
//! is silent) for [`Options::flash_time`], then comes back on the same address with the uploaded tar's version.
//!
//! Not modelled: the 4-connection limit, the link's idle shutdown, parts expiring after 7 days.

use std::collections::HashMap;
use std::io::Write as _;
use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use axum::Router;
use axum::body::{Body, Bytes};
use axum::extract::{DefaultBodyLimit, OriginalUri, Path as UrlPath, State as AxState};
use axum::http::{HeaderMap, HeaderValue, Method, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{delete, get, post, put};
use hmac::{Hmac, KeyInit, Mac};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use tokio::net::{TcpListener, UdpSocket};
use tokio::task::JoinHandle;

/// Largest request body the fake accepts; a bigger upload chunk is `413 too_large`.
pub const MAX_BODY: usize = 64 * 1024 * 1024;
/// Uploads must leave this much free space on the card.
const RESERVE: u64 = 64 * 1024 * 1024;
const PAIRING_SECONDS: u64 = 120;
const MAX_CLIENTS: usize = 8;
const MAX_CODE_TRIES: u32 = 5;
/// Where a firmware upload lands.
const FIRMWARE_PATH: &str = "update.tar";

/// How to start a fake Q2.
#[derive(Clone, Debug)]
pub struct Options {
    /// The folder playing the card (`/mnt/mmc`).
    pub card: PathBuf,
    /// The folder playing `/mnt/data/tether` (paired clients). Defaults to `<card>/.tether/fake-data`.
    pub data: Option<PathBuf>,
    /// The name the Q2 answers with.
    pub name: String,
    /// Where the HTTP link listens. Port 0 picks a free one.
    pub http: SocketAddr,
    /// Where discovery listens (UDP), if at all. The real Q2 uses port 7475.
    pub discovery: Option<SocketAddr>,
    /// The card's size in bytes; free space is this less what the card folder holds.
    pub capacity: u64,
    /// The installed firmware's version (`hello`'s `version`).
    pub version: String,
    /// Whether `hello` lists the `firmware` feature (and has a `version`); off, the Q2 is an older one.
    pub firmware: bool,
    /// Answer the update confirmation by itself, this long after it went up.
    pub firmware_auto: Option<(Answer, Duration)>,
    /// How long a firmware install keeps the link away.
    pub flash_time: Duration,
}

/// OK or Cancel on the Q2's update confirmation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Answer {
    Ok,
    Cancel,
}

impl Options {
    /// A fake on `card` listening on a free localhost port, without discovery: what tests want.
    pub fn for_tests(card: impl Into<PathBuf>) -> Self {
        Options {
            card: card.into(),
            data: None,
            name: "Pocket".into(),
            http: SocketAddr::from(([127, 0, 0, 1], 0)),
            discovery: None,
            capacity: 64_000_000_000,
            version: "V044i".into(),
            firmware: true,
            firmware_auto: None,
            flash_time: Duration::from_secs(1),
        }
    }
}

/// A running fake Q2. Dropping it stops the server.
pub struct FakeQ2 {
    addr: SocketAddr,
    discovery_addr: Option<SocketAddr>,
    shared: Arc<Shared>,
}

impl Drop for FakeQ2 {
    fn drop(&mut self) {
        for t in self.shared.tasks.lock().unwrap_or_else(|e| e.into_inner()).drain(..) {
            t.abort();
        }
    }
}

impl FakeQ2 {
    /// Starts the link (and discovery, if asked) on the current tokio runtime.
    pub async fn start(opts: Options) -> std::io::Result<FakeQ2> {
        let tether = opts.card.join(".tether");
        std::fs::create_dir_all(tether.join("incoming"))?;
        let data = opts.data.clone().unwrap_or_else(|| tether.join("fake-data"));
        std::fs::create_dir_all(&data)?;

        let manifest_path = tether.join("manifest.json");
        let manifest: Manifest = match std::fs::read(&manifest_path) {
            Ok(b) => serde_json::from_slice(&b).map_err(std::io::Error::other)?,
            Err(_) => {
                let mut id = [0u8; 4];
                rand::fill(&mut id);
                Manifest { v: 1, device_id: format!("q2-{}", hex::encode(id)), generation: 0, files: vec![] }
            }
        };
        let clients: Vec<Client> = std::fs::read(data.join("clients.json"))
            .ok()
            .and_then(|b| serde_json::from_slice(&b).ok())
            .unwrap_or_default();
        let state = State {
            manifest,
            clients,
            pairing: None,
            uploads: HashMap::new(),
            journal: vec![],
            journal_last: 0,
            commits: vec![],
            busy_until: None,
            library_held: false,
            interrupt_after: None,
            progress: (None, None),
            version: opts.version.clone(),
            card_firmware: None,
            install: "none",
            battery: 80,
            charging: true,
        };
        let listener = TcpListener::bind(opts.http).await?;
        let addr = listener.local_addr()?;
        let shared = Arc::new(Shared {
            card: opts.card.clone(),
            data,
            name: opts.name.clone(),
            capacity: opts.capacity,
            addr,
            firmware: opts.firmware,
            firmware_auto: opts.firmware_auto,
            flash_time: opts.flash_time,
            offline: tokio::sync::watch::channel(false).0,
            tasks: Mutex::new(vec![]),
            state: Mutex::new(state),
        });
        shared.lock().save_manifest(&shared.card)?;
        serve(&shared, listener);

        let mut discovery_addr = None;
        if let Some(d) = opts.discovery {
            let sock = UdpSocket::bind(d).await?;
            discovery_addr = Some(sock.local_addr()?);
            let shared2 = shared.clone();
            let port = addr.port();
            shared.spawn(async move {
                let shared = shared2;
                let mut buf = [0u8; 512];
                while let Ok((n, from)) = sock.recv_from(&mut buf).await {
                    if &buf[..n] == b"TETHER?1" && !*shared.offline.borrow() {
                        let device_id = shared.lock().manifest.device_id.clone();
                        let answer = json!({"tether": 1, "device_id": device_id, "name": shared.name, "port": port});
                        let _ = sock.send_to(answer.to_string().as_bytes(), from).await;
                    }
                }
            });
        }
        Ok(FakeQ2 { addr, discovery_addr, shared })
    }

    /// The link's address (`host:port`).
    pub fn addr(&self) -> SocketAddr {
        self.addr
    }

    /// The discovery socket's address, when discovery runs.
    pub fn discovery_addr(&self) -> Option<SocketAddr> {
        self.discovery_addr
    }

    /// The card's device id.
    pub fn device_id(&self) -> String {
        self.shared.lock().manifest.device_id.clone()
    }

    /// The six-digit code the Q2 shows while a pairing is open.
    pub fn pairing_code(&self) -> Option<String> {
        self.shared.lock().pairing.as_ref().filter(|p| !p.expired()).map(|p| p.code.clone())
    }

    /// Records something that happened on the player: `event` is a journal event without `seq` and `at`
    /// (`{"type": "played", "path": "…"}`). Returns its seq.
    pub fn push_event(&self, event: Value) -> u64 {
        let mut st = self.shared.lock();
        let seq = st.push_event(event);
        st.save_journal(&self.shared.card);
        seq
    }

    /// Makes the Library busy (a scan running) for the given time: commits answer `409 busy`.
    pub fn set_library_busy(&self, for_: Option<Duration>) {
        self.shared.lock().busy_until = for_.map(|d| Instant::now() + d);
    }

    /// Holds the library (a song playing, a list open): commits answer `202 {"library": "pending"}`.
    pub fn set_library_held(&self, held: bool) {
        self.shared.lock().library_held = held;
    }

    /// The next upload chunk keeps only its first `bytes` bytes, then the connection breaks, as when Wi-Fi drops.
    pub fn interrupt_next_upload_after(&self, bytes: u64) {
        self.shared.lock().interrupt_after = Some(bytes);
    }

    /// The sync progress from the last upload announcement: (item, of).
    pub fn sync_progress(&self) -> (Option<u64>, Option<u64>) {
        self.shared.lock().progress
    }

    /// The commits received so far, oldest first.
    pub fn commits(&self) -> Vec<Value> {
        self.shared.lock().commits.clone()
    }

    /// The manifest as the Q2 has it now.
    pub fn manifest(&self) -> Value {
        serde_json::to_value(&self.shared.lock().manifest).unwrap()
    }

    /// The journal events the desktop has not acknowledged yet.
    pub fn unacked_events(&self) -> Vec<Value> {
        self.shared.lock().journal.clone()
    }

    /// Sets what the battery reports (percent) and whether it charges.
    pub fn set_battery(&self, percent: u8, charging: bool) {
        let mut st = self.shared.lock();
        st.battery = percent;
        st.charging = charging;
    }

    /// The installed firmware's version.
    pub fn version(&self) -> String {
        self.shared.lock().version.clone()
    }

    /// Where an install stands: `none`, `asked` or `declined`.
    pub fn install_state(&self) -> &'static str {
        self.shared.lock().install
    }

    /// Whether the link is away (a firmware flashing).
    pub fn flashing(&self) -> bool {
        *self.shared.offline.borrow()
    }

    /// OK or Cancel on the update confirmation; false when none is up.
    pub fn answer_firmware(&self, answer: Answer) -> bool {
        answer_firmware(&self.shared, answer)
    }

    /// The paired clients' names.
    pub fn client_names(&self) -> Vec<String> {
        self.shared.lock().clients.iter().map(|c| c.name.clone()).collect()
    }
}

// ---------------------------------------------------------------------------------------------------------------
// State

struct Shared {
    card: PathBuf,
    data: PathBuf,
    name: String,
    capacity: u64,
    /// The link's address, kept over a flash.
    addr: SocketAddr,
    firmware: bool,
    firmware_auto: Option<(Answer, Duration)>,
    flash_time: Duration,
    /// True while a firmware flashes: the server stops and discovery is silent.
    offline: tokio::sync::watch::Sender<bool>,
    /// The server, discovery and flash tasks, aborted when the fake is dropped.
    tasks: Mutex<Vec<JoinHandle<()>>>,
    state: Mutex<State>,
}

impl Shared {
    fn lock(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn spawn(&self, f: impl std::future::Future<Output = ()> + Send + 'static) {
        let mut tasks = self.tasks.lock().unwrap_or_else(|e| e.into_inner());
        tasks.retain(|t| !t.is_finished());
        tasks.push(tokio::spawn(f));
    }
}

/// Serves the link on `listener` until a flash takes it offline.
fn serve(sh: &Arc<Shared>, listener: TcpListener) {
    let app = router(sh.clone());
    let mut offline = sh.offline.subscribe();
    sh.spawn(async move {
        let _ = axum::serve(listener, app)
            .with_graceful_shutdown(async move {
                let _ = offline.wait_for(|o| *o).await;
            })
            .await;
    });
}

fn answer_firmware(sh: &Arc<Shared>, answer: Answer) -> bool {
    let mut st = sh.lock();
    if st.install != "asked" {
        return false;
    }
    match answer {
        Answer::Cancel => st.install = "declined",
        Answer::Ok => {
            st.install = "none";
            drop(st);
            let sh2 = sh.clone();
            sh.spawn(flash(sh2));
        }
    }
    true
}

/// The OK: the Q2 restarts into its recovery system, flashes and starts the new firmware with the link.
async fn flash(sh: Arc<Shared>) {
    // Let the answer that pressed OK go out first.
    tokio::time::sleep(Duration::from_millis(150)).await;
    sh.offline.send_replace(true);
    tokio::time::sleep(sh.flash_time).await;
    {
        let mut st = sh.lock();
        if let Some(v) = st.card_firmware.as_ref().and_then(|c| c.version.clone()) {
            st.version = v;
        }
        st.card_firmware = None;
        st.install = "none";
        st.uploads.clear();
    }
    let listener = loop {
        match TcpListener::bind(sh.addr).await {
            Ok(l) => break l,
            Err(_) => tokio::time::sleep(Duration::from_millis(50)).await,
        }
    };
    sh.offline.send_replace(false);
    serve(&sh, listener);
}

/// The card's `update.tar` as the Q2 knows it.
#[derive(Clone, serde::Serialize)]
struct CardFirmware {
    size: u64,
    sha256: String,
    version: Option<String>,
}

/// The model and version from an update's first member, `firmware_v20.info` (its first two lines).
fn update_identity(bytes: &[u8]) -> Option<(String, String)> {
    let h = bytes.get(..512)?;
    let name = &h[..h[..100].iter().position(|&b| b == 0).unwrap_or(100)];
    if name != b"firmware_v20.info" {
        return None;
    }
    let size_text = std::str::from_utf8(&h[124..136]).ok()?.trim_matches(|c: char| c == '\0' || c == ' ');
    let size = usize::from_str_radix(size_text, 8).ok()?;
    let text = std::str::from_utf8(bytes.get(512..512 + size)?).ok()?;
    let mut lines = text.lines();
    Some((lines.next()?.trim().to_string(), lines.next()?.trim().to_string()))
}

#[derive(serde::Serialize, serde::Deserialize, Clone)]
struct Manifest {
    v: u32,
    device_id: String,
    generation: u64,
    files: Vec<ManifestFile>,
}

#[derive(serde::Serialize, serde::Deserialize, Clone)]
struct ManifestFile {
    path: String,
    size: u64,
    sha256: String,
    kind: String,
    added: u64,
}

#[derive(serde::Serialize, serde::Deserialize, Clone)]
struct Client {
    client_id: String,
    name: String,
    token: String,
    seq: u64,
    paired_at: u64,
}

struct Pairing {
    id: String,
    client_id: String,
    client_name: String,
    code: String,
    expires: Instant,
    wrong: u32,
}

impl Pairing {
    fn expired(&self) -> bool {
        Instant::now() >= self.expires
    }
}

struct Upload {
    path: String,
    size: u64,
    kind: String,
}

struct State {
    manifest: Manifest,
    clients: Vec<Client>,
    pairing: Option<Pairing>,
    uploads: HashMap<String, Upload>,
    journal: Vec<Value>,
    journal_last: u64,
    commits: Vec<Value>,
    busy_until: Option<Instant>,
    /// Commits answer `202 pending`, as when a song plays or a list is open on the Q2.
    library_held: bool,
    interrupt_after: Option<u64>,
    /// The sync's progress the desktop last announced ("Syncing · 3 of 12").
    progress: (Option<u64>, Option<u64>),
    /// The installed firmware.
    version: String,
    card_firmware: Option<CardFirmware>,
    /// `none`, `asked`, `declined`.
    install: &'static str,
    battery: u8,
    charging: bool,
}

impl State {
    fn save_manifest(&self, card: &Path) -> std::io::Result<()> {
        let path = card.join(".tether/manifest.json");
        write_atomic(&path, &serde_json::to_vec(&self.manifest).unwrap())
    }

    fn save_clients(&self, data: &Path) {
        let _ = write_atomic(&data.join("clients.json"), &serde_json::to_vec(&self.clients).unwrap());
    }

    fn save_journal(&self, card: &Path) {
        let mut out = Vec::new();
        for e in &self.journal {
            out.extend_from_slice(e.to_string().as_bytes());
            out.push(b'\n');
        }
        let _ = write_atomic(&card.join(".tether/journal.jsonl"), &out);
    }

    fn push_event(&mut self, mut event: Value) -> u64 {
        self.journal_last += 1;
        let seq = self.journal_last;
        if let Some(o) = event.as_object_mut() {
            o.insert("seq".into(), json!(seq));
            o.entry("at").or_insert(json!(now()));
        }
        self.journal.push(event);
        if self.journal.len() > 10_000 {
            self.journal.remove(0);
        }
        seq
    }

    fn bump(&mut self, card: &Path) -> Result<u64, ApiError> {
        self.manifest.generation += 1;
        self.save_manifest(card).map_err(io_err)?;
        Ok(self.manifest.generation)
    }
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

fn write_atomic(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let tmp = path.with_extension("tmp");
    let mut f = std::fs::File::create(&tmp)?;
    f.write_all(bytes)?;
    f.sync_all()?;
    std::fs::rename(&tmp, path)
}

// ---------------------------------------------------------------------------------------------------------------
// Errors

struct ApiError {
    status: StatusCode,
    code: &'static str,
    message: String,
    extra: Value,
    retry_after: Option<u64>,
}

fn api(status: u16, code: &'static str, message: impl Into<String>) -> ApiError {
    ApiError {
        status: StatusCode::from_u16(status).unwrap(),
        code,
        message: message.into(),
        extra: json!({}),
        retry_after: None,
    }
}

impl ApiError {
    fn with(mut self, key: &str, value: Value) -> Self {
        self.extra[key] = value;
        self
    }
}

fn io_err(e: std::io::Error) -> ApiError {
    api(503, "card_missing", format!("card i/o: {e}"))
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let mut body = self.extra;
        body["error"] = json!(self.code);
        body["message"] = json!(self.message);
        let mut res = (self.status, axum::Json(body)).into_response();
        if let Some(s) = self.retry_after {
            res.headers_mut().insert("Retry-After", HeaderValue::from(s));
        }
        res
    }
}

type ApiResult = Result<Response, ApiError>;

fn ok(status: u16, body: Value) -> ApiResult {
    Ok((StatusCode::from_u16(status).unwrap(), axum::Json(body)).into_response())
}

fn parse_json(body: &[u8]) -> Result<Value, ApiError> {
    serde_json::from_slice::<Value>(body)
        .ok()
        .filter(Value::is_object)
        .ok_or_else(|| api(400, "bad_request", "body is not a JSON object"))
}

fn str_field<'a>(v: &'a Value, key: &str) -> Result<&'a str, ApiError> {
    v[key].as_str().ok_or_else(|| api(400, "bad_request", format!("missing \"{key}\"")))
}

// ---------------------------------------------------------------------------------------------------------------
// Paths (the Q2 refuses what the rules in "Paths" forbid)

fn check_path(path: &str) -> Result<(), ApiError> {
    use unicode_normalization::UnicodeNormalization;
    let bad = |why: &str| Err(api(400, "bad_path", format!("{path:?}: {why}")));
    if !["Music/", "Podcasts/", "_explaylist_data/"].iter().any(|p| path.starts_with(p)) {
        return bad("must start with Music/, Podcasts/ or _explaylist_data/");
    }
    if path.len() > 1024 {
        return bad("longer than 1024 bytes");
    }
    if path.nfc().collect::<String>() != path {
        return bad("not NFC");
    }
    for seg in path.split('/') {
        if seg.is_empty() || seg == "." || seg == ".." || seg.starts_with('.') {
            return bad("empty, dot or hidden segment");
        }
        if seg.len() > 255 {
            return bad("segment longer than 255 bytes");
        }
        if seg.chars().any(|c| c.is_control() || "\"*:<>?|\\".contains(c)) {
            return bad("character FAT refuses");
        }
        if seg.ends_with('.') || seg.ends_with(' ') {
            return bad("segment ends in a dot or space");
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------------------------------------------
// Signing

/// Checks the signature headers; on success the client's seq moves on and its index is returned.
fn verify(
    sh: &Shared,
    st: &mut State,
    method: &Method,
    uri: &str,
    headers: &HeaderMap,
    body: &[u8],
) -> Result<usize, ApiError> {
    let h = |name: &str| headers.get(name).and_then(|v| v.to_str().ok());
    let (Some(client), Some(seq), Some(sig)) = (h("X-Tether-Client"), h("X-Tether-Seq"), h("X-Tether-Sig")) else {
        return Err(api(401, "unpaired", "request is not signed"));
    };
    let Some(i) = st.clients.iter().position(|c| c.client_id == client) else {
        return Err(api(401, "unpaired", "unknown client"));
    };
    let seq: u64 = seq.parse().map_err(|_| api(401, "bad_signature", "bad seq header"))?;
    // The key is the token as text (its 64 hex characters).
    let key = st.clients[i].token.as_bytes().to_vec();
    let msg = format!("{}\n{}\n{}\n{}", method.as_str(), uri, seq, hex::encode(Sha256::digest(body)));
    let mut mac = Hmac::<Sha256>::new_from_slice(&key).expect("any key length");
    mac.update(msg.as_bytes());
    let sig = hex::decode(sig).map_err(|_| api(401, "bad_signature", "signature is not hex"))?;
    mac.verify_slice(&sig).map_err(|_| api(401, "bad_signature", "signature does not match"))?;
    if seq <= st.clients[i].seq {
        let last = st.clients[i].seq;
        return Err(api(401, "stale", format!("seq {seq} is not above {last}")).with("seq", json!(last)));
    }
    st.clients[i].seq = seq;
    st.save_clients(&sh.data);
    Ok(i)
}

fn uri_str(uri: &OriginalUri) -> String {
    uri.0.path_and_query().map(|p| p.as_str().to_string()).unwrap_or_else(|| uri.0.path().to_string())
}

fn query_param(uri: &OriginalUri, key: &str) -> Option<String> {
    let q = uri.0.query()?;
    q.split('&').find_map(|kv| {
        let (k, v) = kv.split_once('=')?;
        (k == key).then(|| percent_encoding::percent_decode_str(v).decode_utf8_lossy().into_owned())
    })
}

// ---------------------------------------------------------------------------------------------------------------
// Routes

type S = AxState<Arc<Shared>>;

fn router(shared: Arc<Shared>) -> Router {
    Router::new()
        .route("/v1/hello", get(hello))
        .route("/v1/pair/start", post(pair_start))
        .route("/v1/pair/finish", post(pair_finish))
        .route("/v1/pair", delete(pair_forget))
        .route("/v1/status", get(status))
        .route("/v1/manifest", get(manifest))
        .route("/v1/uploads", post(upload_start))
        .route("/v1/uploads/{sha}", put(upload_put).delete(upload_drop))
        .route("/v1/files", delete(delete_file))
        .route("/v1/commit", post(commit))
        .route("/v1/journal", get(journal))
        .route("/v1/journal/ack", post(journal_ack))
        .route("/v1/firmware", get(firmware))
        .route("/v1/firmware/install", post(firmware_install))
        .route("/_fake/pairing", get(fake_pairing))
        .route("/_fake/journal", post(fake_journal))
        .route("/_fake/firmware", post(fake_firmware))
        .fallback(|| async { api(404, "not_found", "no such call") })
        .layer(DefaultBodyLimit::max(MAX_BODY + 1))
        .with_state(shared)
}

async fn hello(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap) -> ApiResult {
    let mut st = sh.lock();
    let paired =
        headers.contains_key("X-Tether-Sig") && verify(&sh, &mut st, &method, &uri_str(&uri), &headers, b"").is_ok();
    let mut body = json!({"tether": 1, "device_id": st.manifest.device_id, "name": sh.name, "model": "Shanling Q2",
                          "firmware": "Tether 0.4 (fake)", "paired": paired});
    if sh.firmware {
        body["version"] = json!(st.version);
        body["features"] = json!(["firmware"]);
    }
    ok(200, body)
}

async fn pair_start(AxState(sh): S, body: Bytes) -> ApiResult {
    let v = parse_json(&body)?;
    let client_id = str_field(&v, "client_id")?.to_string();
    let client_name = str_field(&v, "client_name")?.to_string();
    let mut id = [0u8; 8];
    rand::fill(&mut id);
    let code = format!("{:06}", rand::random_range(0..1_000_000u32));
    println!("Pair with {client_name}? {} {}", &code[..3], &code[3..]);
    let p = Pairing {
        id: hex::encode(id),
        client_id,
        client_name,
        code,
        expires: Instant::now() + Duration::from_secs(PAIRING_SECONDS),
        wrong: 0,
    };
    let res = json!({"pairing": p.id, "expires_in": PAIRING_SECONDS});
    sh.lock().pairing = Some(p);
    ok(200, res)
}

async fn pair_finish(AxState(sh): S, body: Bytes) -> ApiResult {
    let v = parse_json(&body)?;
    let (id, client_id, code) = (str_field(&v, "pairing")?, str_field(&v, "client_id")?, str_field(&v, "code")?);
    let mut st = sh.lock();
    let Some(p) = st.pairing.as_mut().filter(|p| p.id == id && !p.expired()) else {
        return Err(api(404, "not_found", "no such pairing (expired or cancelled)"));
    };
    if p.client_id != client_id {
        return Err(api(400, "bad_request", "pairing belongs to another client"));
    }
    if p.wrong >= MAX_CODE_TRIES {
        return Err(api(423, "pairing_locked", "too many wrong codes; start again"));
    }
    if p.code != code {
        p.wrong += 1;
        if p.wrong >= MAX_CODE_TRIES {
            return Err(api(423, "pairing_locked", "too many wrong codes; start again"));
        }
        return Err(api(401, "bad_code", "wrong code"));
    }
    let name = p.client_name.clone();
    st.pairing = None;
    let mut token = [0u8; 32];
    rand::fill(&mut token);
    let token = hex::encode(token);
    st.clients.retain(|c| c.client_id != client_id);
    if st.clients.len() >= MAX_CLIENTS {
        st.clients.sort_by_key(|c| c.paired_at);
        st.clients.remove(0);
    }
    st.clients.push(Client { client_id: client_id.into(), name, token: token.clone(), seq: 0, paired_at: now() });
    st.save_clients(&sh.data);
    ok(200, json!({"device_id": st.manifest.device_id, "token": token}))
}

async fn pair_forget(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let mut st = sh.lock();
    let i = verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    st.clients.remove(i);
    st.save_clients(&sh.data);
    ok(200, json!({}))
}

fn dir_size(p: &Path) -> u64 {
    let Ok(rd) = std::fs::read_dir(p) else { return 0 };
    rd.flatten()
        .map(|e| match e.file_type() {
            Ok(t) if t.is_dir() => dir_size(&e.path()),
            _ => e.metadata().map(|m| m.len()).unwrap_or(0),
        })
        .sum()
}

fn free_space(sh: &Shared) -> u64 {
    sh.capacity.saturating_sub(dir_size(&sh.card))
}

async fn status(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let free = free_space(&sh);
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let managed: u64 = st.manifest.files.iter().map(|f| f.size).sum();
    ok(
        200,
        json!({"battery": st.battery, "charging": st.charging,
               "card": {"present": true, "total": sh.capacity, "free": free, "managed": managed},
               "playing": false, "link": {"via": "wifi", "idle_off_in": null},
               "manifest_generation": st.manifest.generation, "journal_last": st.journal_last}),
    )
}

async fn manifest(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    if let Some(g) = query_param(&uri, "if_generation")
        && g.parse::<u64>().ok() == Some(st.manifest.generation)
    {
        return Ok(StatusCode::NOT_MODIFIED.into_response());
    }
    ok(200, serde_json::to_value(&st.manifest).unwrap())
}

fn part_path(sh: &Shared, sha: &str) -> PathBuf {
    sh.card.join(".tether/incoming").join(format!("{sha}.part"))
}

fn is_sha(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// A path on the card taken by something the desktop did not place.
fn unmanaged_at(sh: &Shared, st: &State, path: &str) -> bool {
    sh.card.join(path).exists() && !st.manifest.files.iter().any(|f| f.path == path)
}

async fn upload_start(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let free = free_space(&sh);
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let v = parse_json(&body)?;
    let path = str_field(&v, "path")?.to_string();
    let sha = str_field(&v, "sha256")?.to_string();
    let kind = str_field(&v, "kind")?.to_string();
    let size = v["size"].as_u64().ok_or_else(|| api(400, "bad_request", "missing \"size\""))?;
    let kinds: &[&str] =
        if sh.firmware { &["music", "podcast", "playlist", "firmware"] } else { &["music", "podcast", "playlist"] };
    if !is_sha(&sha) || !kinds.contains(&kind.as_str()) {
        return Err(api(400, "bad_request", "bad sha256 or kind"));
    }
    let offset = std::fs::metadata(part_path(&sh, &sha)).map(|m| m.len()).unwrap_or(0);
    if kind == "firmware" || path == FIRMWARE_PATH {
        // That path takes only that kind and that kind only that path; room is the size twice and 64 MB.
        if kind != "firmware" || path != FIRMWARE_PATH {
            return Err(api(400, "bad_path", "update.tar takes only a firmware, a firmware only update.tar"));
        }
        let replaced = std::fs::metadata(sh.card.join(FIRMWARE_PATH)).map(|m| m.len()).unwrap_or(0);
        if (2 * size).saturating_sub(offset) > (free + replaced).saturating_sub(RESERVE) {
            return Err(api(507, "no_space", "not enough space on the card for the firmware"));
        }
    } else {
        check_path(&path)?;
        if unmanaged_at(&sh, &st, &path) {
            return Err(api(409, "conflict", "the path exists and is not managed"));
        }
        if size.saturating_sub(offset) > free.saturating_sub(RESERVE) {
            return Err(api(507, "no_space", "not enough space on the card"));
        }
    }
    if let Some(p) = v.get("progress") {
        st.progress = (p["item"].as_u64(), p["of"].as_u64());
    }
    st.uploads.insert(sha.clone(), Upload { path, size, kind });
    ok(200, json!({"upload": sha, "offset": offset}))
}

fn parse_range(h: &str) -> Option<(u64, u64, u64)> {
    let r = h.strip_prefix("bytes ")?;
    let (range, size) = r.split_once('/')?;
    let (a, b) = range.split_once('-')?;
    Some((a.parse().ok()?, b.parse().ok()?, size.parse().ok()?))
}

async fn upload_put(
    AxState(sh): S,
    UrlPath(sha): UrlPath<String>,
    method: Method,
    uri: OriginalUri,
    headers: HeaderMap,
    body: Bytes,
) -> ApiResult {
    if body.len() > MAX_BODY {
        return Err(api(413, "too_large", "chunk larger than 64 MB"));
    }
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let Some(up) = st.uploads.get(&sha) else {
        return Err(api(404, "not_found", "no such upload; POST /v1/uploads first"));
    };
    let (path, size, kind) = (up.path.clone(), up.size, up.kind.clone());
    let part = part_path(&sh, &sha);
    let have = std::fs::metadata(&part).map(|m| m.len()).unwrap_or(0);
    let bad_range = |why: &str| api(400, "bad_range", why.to_string()).with("offset", json!(have));
    let range_header = headers.get("Content-Range").and_then(|v| v.to_str().ok()).unwrap_or("");
    // `bytes */<size>` with no body: the part is complete, check and place it.
    let finish =
        body.is_empty() && range_header.strip_prefix("bytes */").and_then(|s| s.parse::<u64>().ok()) == Some(size);
    if finish && have != size {
        return Err(bad_range("the part is not complete"));
    }
    if !finish {
        let Some((start, end, total)) = parse_range(range_header) else {
            return Err(bad_range("missing or bad Content-Range"));
        };
        if total != size || start != have || end < start || end >= size || end - start + 1 != body.len() as u64 {
            return Err(bad_range("range does not continue the part"));
        }
    }
    let interrupt = st.interrupt_after.take();
    let keep = interrupt.map_or(body.len(), |n| (n as usize).min(body.len()));
    let mut f = std::fs::OpenOptions::new().create(true).append(true).open(&part).map_err(io_err)?;
    f.write_all(&body[..keep]).map_err(io_err)?;
    f.sync_all().map_err(io_err)?;
    drop(f);
    if interrupt.is_some() {
        // A broken connection: the status line goes out, the body never completes.
        let broken = futures_util::stream::once(async { Err::<Bytes, _>(std::io::Error::other("link dropped")) });
        return Ok((StatusCode::OK, Body::from_stream(broken)).into_response());
    }
    let have = have + keep as u64;
    if have < size {
        return ok(200, json!({"offset": have}));
    }

    let bytes = std::fs::read(&part).map_err(io_err)?;
    if hex::encode(Sha256::digest(&bytes)) != sha {
        let _ = std::fs::remove_file(&part);
        st.uploads.remove(&sha);
        return Err(api(422, "hash_mismatch", "the file's SHA-256 does not match"));
    }
    if kind == "firmware" {
        // Replaces the card's update.tar; the manifest doesn't change.
        let version = update_identity(&bytes).map(|(_, v)| v);
        std::fs::rename(&part, sh.card.join(FIRMWARE_PATH)).map_err(io_err)?;
        st.uploads.remove(&sha);
        st.card_firmware = Some(CardFirmware { size, sha256: sha, version });
        return ok(201, json!({"path": FIRMWARE_PATH, "generation": st.manifest.generation}));
    }
    if unmanaged_at(&sh, &st, &path) {
        return Err(api(409, "conflict", "the path exists and is not managed"));
    }
    let dest = sh.card.join(&path);
    std::fs::create_dir_all(dest.parent().unwrap()).map_err(io_err)?;
    std::fs::rename(&part, &dest).map_err(io_err)?;
    st.uploads.remove(&sha);
    st.manifest.files.retain(|f| f.path != path);
    st.manifest.files.push(ManifestFile { path: path.clone(), size, sha256: sha, kind, added: now() });
    let generation = st.bump(&sh.card)?;
    ok(201, json!({"path": path, "generation": generation}))
}

async fn upload_drop(
    AxState(sh): S,
    UrlPath(sha): UrlPath<String>,
    method: Method,
    uri: OriginalUri,
    headers: HeaderMap,
    body: Bytes,
) -> ApiResult {
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let had = st.uploads.remove(&sha).is_some();
    let removed = std::fs::remove_file(part_path(&sh, &sha)).is_ok();
    if !had && !removed {
        return Err(api(404, "not_found", "no such upload"));
    }
    ok(200, json!({}))
}

async fn delete_file(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let path = query_param(&uri, "path").ok_or_else(|| api(400, "bad_request", "missing path"))?;
    check_path(&path)?;
    if !st.manifest.files.iter().any(|f| f.path == path) {
        return Err(if sh.card.join(&path).exists() {
            api(403, "not_managed", "the desktop did not place this file")
        } else {
            api(404, "not_found", "no such file")
        });
    }
    let full = sh.card.join(&path);
    match std::fs::remove_file(&full) {
        Ok(()) => {}
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
        Err(e) => return Err(io_err(e)),
    }
    // Empty folders under Music/ and Podcasts/ go too (not the top folders themselves).
    let mut dir = full.parent().map(Path::to_path_buf);
    while let Some(d) = dir {
        let rel = d.strip_prefix(&sh.card).unwrap_or(&d);
        if rel.components().count() < 2 || !(rel.starts_with("Music") || rel.starts_with("Podcasts")) {
            break;
        }
        if std::fs::remove_dir(&d).is_err() {
            break;
        }
        dir = d.parent().map(Path::to_path_buf);
    }
    st.manifest.files.retain(|f| f.path != path);
    let generation = st.bump(&sh.card)?;
    ok(200, json!({"generation": generation}))
}

async fn commit(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let v = parse_json(&body)?;
    if !v["added"].is_array() || !v["removed"].is_array() {
        return Err(api(400, "bad_request", "added and removed must be arrays"));
    }
    if let Some(until) = st.busy_until.filter(|u| *u > Instant::now()) {
        let mut e = api(409, "busy", "the Library is scanning");
        e.retry_after = Some(until.saturating_duration_since(Instant::now()).as_secs().max(1));
        return Err(e);
    }
    st.commits.push(v);
    if st.library_held {
        return ok(202, json!({"library": "pending"}));
    }
    ok(200, json!({"library": "updated"}))
}

async fn journal(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let after: u64 = query_param(&uri, "after").and_then(|a| a.parse().ok()).unwrap_or(0);
    let events: Vec<Value> = st.journal.iter().filter(|e| e["seq"].as_u64().unwrap_or(0) > after).cloned().collect();
    ok(200, json!({"events": events, "last": st.journal_last}))
}

async fn journal_ack(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let v = parse_json(&body)?;
    let upto = v["upto"].as_u64().ok_or_else(|| api(400, "bad_request", "missing \"upto\""))?;
    st.journal.retain(|e| e["seq"].as_u64().unwrap_or(0) > upto);
    st.save_journal(&sh.card);
    ok(200, json!({}))
}

async fn firmware(AxState(sh): S, method: Method, uri: OriginalUri, headers: HeaderMap, body: Bytes) -> ApiResult {
    if !sh.firmware {
        return Err(api(404, "not_found", "no such call"));
    }
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    ok(200, json!({"version": st.version, "card": st.card_firmware, "install": st.install}))
}

async fn firmware_install(
    AxState(sh): S,
    method: Method,
    uri: OriginalUri,
    headers: HeaderMap,
    body: Bytes,
) -> ApiResult {
    if !sh.firmware {
        return Err(api(404, "not_found", "no such call"));
    }
    let mut st = sh.lock();
    verify(&sh, &mut st, &method, &uri_str(&uri), &headers, &body)?;
    let v = parse_json(&body)?;
    let sha = str_field(&v, "sha256")?.to_string();
    // The Q2 reads the card's update.tar back and checks its hash, its first member and its version.
    let Ok(bytes) = std::fs::read(sh.card.join(FIRMWARE_PATH)) else {
        return Err(api(404, "not_found", "no update.tar on the card"));
    };
    if hex::encode(Sha256::digest(&bytes)) != sha {
        return Err(api(404, "not_found", "the card's update.tar has another hash"));
    }
    let Some((model, version)) = update_identity(&bytes) else {
        return Err(api(422, "bad_firmware", "update.tar doesn't start with firmware_v20.info"));
    };
    if model != "Shanling Q2" {
        return Err(api(422, "bad_firmware", format!("update.tar is for {model}")));
    }
    if version == st.version {
        return Err(api(409, "same_version", format!("{version} is installed")));
    }
    if st.battery < 16 && !st.charging {
        return Err(api(409, "battery_low", format!("battery {}%", st.battery)));
    }
    st.card_firmware = Some(CardFirmware { size: bytes.len() as u64, sha256: sha, version: Some(version) });
    st.install = "asked";
    drop(st);
    if let Some((answer, after)) = sh.firmware_auto {
        let sh2 = sh.clone();
        sh.spawn(async move {
            tokio::time::sleep(after).await;
            answer_firmware(&sh2, answer);
        });
    }
    ok(202, json!({"install": "asked"}))
}

async fn fake_firmware(AxState(sh): S, body: Bytes) -> ApiResult {
    let v = parse_json(&body)?;
    let answer = match str_field(&v, "answer")? {
        "ok" => Answer::Ok,
        "cancel" => Answer::Cancel,
        _ => return Err(api(400, "bad_request", "answer is ok or cancel")),
    };
    if !answer_firmware(&sh, answer) {
        return Err(api(409, "conflict", "no update confirmation is up"));
    }
    ok(200, json!({"install": sh.lock().install}))
}

async fn fake_pairing(AxState(sh): S) -> ApiResult {
    let st = sh.lock();
    let code = st.pairing.as_ref().filter(|p| !p.expired()).map(|p| p.code.clone());
    ok(200, json!({"code": code}))
}

async fn fake_journal(AxState(sh): S, body: Bytes) -> ApiResult {
    let v = parse_json(&body)?;
    str_field(&v, "type")?;
    let mut st = sh.lock();
    let seq = st.push_event(v);
    st.save_journal(&sh.card);
    ok(200, json!({"seq": seq}))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paths() {
        assert!(check_path("Music/A/B/01 C.flac").is_ok());
        assert!(check_path("Podcasts/S/001 E.mp3").is_ok());
        assert!(check_path("Video/x.mp4").is_err());
        assert!(check_path("Music/../x").is_err());
        assert!(check_path("Music/.hidden/x").is_err());
        assert!(check_path("Music/A:B/x").is_err());
        assert!(check_path("Music/A./x").is_err());
        assert!(check_path("Music//x").is_err());
        assert!(check_path("Music/Bjo\u{308}rk/x").is_err());
    }
}
