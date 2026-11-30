//! A firmware install over the link: check the file, refuse the installed version, upload it as `update.tar`, ask
//! the Q2 to install it, wait for the OK on its screen, then (the link gone while it flashes) wait for it to answer
//! `hello` again and compare its version.

use std::net::SocketAddr;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use serde::Serialize;

use super::{CARD_PATH, FirmwareError, FirmwareEvent, FirmwareFile, Flavor, MIN_BATTERY};
use crate::device::{self, DeviceClient, DeviceError, ErrorCode, Hello, InstallState, Kind, UploadRequest};

/// How to look for the Q2 after it flashed.
#[derive(Clone, Debug)]
pub enum Discovery {
    /// The broadcast on every interface (the app).
    Broadcast,
    /// The query to these addresses only.
    At(Vec<SocketAddr>),
    /// Only its last address (tests).
    Off,
}

#[derive(Clone, Debug)]
pub struct InstallOptions {
    /// How often the Q2 is asked while the confirmation is up, and looked for while it flashes.
    pub poll: Duration,
    /// How long the confirmation may stay up.
    pub confirm_timeout: Duration,
    /// How long the Q2 may stay away while it flashes and restarts.
    pub back_timeout: Duration,
    pub discovery: Discovery,
}

impl Default for InstallOptions {
    fn default() -> Self {
        InstallOptions {
            poll: Duration::from_secs(2),
            confirm_timeout: Duration::from_secs(10 * 60),
            back_timeout: Duration::from_secs(20 * 60),
            discovery: Discovery::Broadcast,
        }
    }
}

/// How an install ended.
#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    /// The Q2 is back with the new version.
    Updated,
    /// Cancelled on the Q2 (or its own checks refused, e.g. its battery).
    Declined,
    /// The Q2 is back, still with the old version.
    NotUpdated,
    /// A firmware without the link (Shanling's) is flashing: the Q2 won't answer again.
    NoLink,
}

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct InstallReport {
    pub outcome: Outcome,
    /// The version the Q2 runs now (as far as this desktop knows).
    pub version: Option<String>,
    /// The Q2's `hello` when it came back (signed when it still knows this desktop).
    pub hello: Option<Hello>,
}

fn cancelled(cancel: &AtomicBool) -> bool {
    cancel.load(Ordering::Relaxed)
}

/// Sleeps `d`, waking early when cancelled.
async fn nap(d: Duration, cancel: &AtomicBool) -> Result<(), FirmwareError> {
    let until = Instant::now() + d;
    while Instant::now() < until {
        if cancelled(cancel) {
            return Err(FirmwareError::Cancelled);
        }
        tokio::time::sleep(until.saturating_duration_since(Instant::now()).min(Duration::from_millis(100))).await;
    }
    if cancelled(cancel) {
        return Err(FirmwareError::Cancelled);
    }
    Ok(())
}

/// The link went away (the Q2 restarting), as opposed to the Q2 answering with an error.
fn gone(e: &DeviceError) -> bool {
    e.is_transient() || matches!(e.code(), Some(ErrorCode::ShuttingDown))
}

/// The Q2's refusals in the user's words.
fn refusal(e: DeviceError, file: &FirmwareFile, installed: Option<&str>) -> FirmwareError {
    let DeviceError::Remote { code, message, .. } = &e else { return e.into() };
    match code {
        ErrorCode::NoSpace => FirmwareError::NoSpace { need: file.room() },
        ErrorCode::CardMissing => FirmwareError::CardMissing,
        ErrorCode::NotFound => FirmwareError::Missing,
        ErrorCode::SameVersion => {
            FirmwareError::SameVersion { version: installed.unwrap_or(&file.version).to_string() }
        }
        ErrorCode::BatteryLow => FirmwareError::BatteryLow { battery: format!("under {MIN_BATTERY}%") },
        ErrorCode::BadFirmware => {
            FirmwareError::Refused(if message.is_empty() { "it isn't a Q2 update".into() } else { message.clone() })
        }
        _ => e.into(),
    }
}

/// Installs the `update.tar` at `path` on the Q2 behind `client`, emitting [`FirmwareEvent`]s. `cancel` stops the
/// upload between chunks, or the waiting (the Q2 then still asks, or still flashes).
pub async fn install(
    client: Arc<DeviceClient>,
    path: &std::path::Path,
    opts: &InstallOptions,
    events: &(dyn Fn(FirmwareEvent) + Send + Sync),
    cancel: &AtomicBool,
) -> Result<InstallReport, FirmwareError> {
    let p = path.to_path_buf();
    let file = tokio::task::spawn_blocking(move || super::check(&p))
        .await
        .map_err(|e| FirmwareError::Io(std::io::Error::other(e)))??;

    let hello = client.hello().await?;
    if !hello.has("firmware") {
        return Err(FirmwareError::Unsupported { name: hello.name });
    }
    let installed = hello.version.clone();
    events(FirmwareEvent::Checked {
        version: file.version.clone(),
        size: file.size,
        flavor: file.flavor,
        installed: installed.clone(),
    });
    if installed.as_deref() == Some(file.version.as_str()) {
        return Err(FirmwareError::SameVersion { version: file.version });
    }
    let status = client.status().await?;
    if !status.card.present {
        return Err(FirmwareError::CardMissing);
    }
    if let Some(b) = status.battery
        && b < MIN_BATTERY
        && !status.charging
    {
        return Err(FirmwareError::BatteryLow { battery: format!("{b}%") });
    }

    let req = UploadRequest {
        local: &file.path,
        path: CARD_PATH,
        size: file.size,
        sha256: &file.sha256,
        kind: Kind::Firmware,
        progress: None,
    };
    let size = file.size;
    let mut progress = |done: u64| events(FirmwareEvent::Uploading { done, size });
    match client.upload(&req, &mut progress, Some(cancel)).await {
        Ok(_) => {}
        Err(DeviceError::Cancelled) => return Err(FirmwareError::Cancelled),
        Err(e) => return Err(refusal(e, &file, installed.as_deref())),
    }
    if cancelled(cancel) {
        return Err(FirmwareError::Cancelled);
    }
    if let Err(e) = client.firmware_install(&file.sha256).await {
        return Err(refusal(e, &file, installed.as_deref()));
    }

    let mut client = client;
    loop {
        // The confirmation is up: poll until it is answered, or the link goes (the OK restarts the Q2).
        events(FirmwareEvent::Confirm);
        let asked = Instant::now();
        loop {
            nap(opts.poll, cancel).await?;
            match client.firmware().await {
                Ok(s) if s.install == InstallState::Declined => {
                    return Ok(InstallReport { outcome: Outcome::Declined, version: installed, hello: None });
                }
                Ok(_) => {}
                Err(e) if gone(&e) => break,
                Err(e) => return Err(e.into()),
            }
            if asked.elapsed() > opts.confirm_timeout {
                return Err(FirmwareError::NoAnswer { minutes: opts.confirm_timeout.as_secs() / 60 });
            }
        }

        events(FirmwareEvent::Installing);
        if file.flavor == Flavor::Stock {
            return Ok(InstallReport { outcome: Outcome::NoLink, version: Some(file.version), hello: None });
        }
        let (back, open) = wait_back(&client, opts, cancel).await?;
        client = back;
        let now = open.version.clone();
        if now.as_deref() == Some(file.version.as_str()) || (now.is_some() && now != installed) {
            let hello = client.hello().await.ok().or(Some(open));
            return Ok(InstallReport { outcome: Outcome::Updated, version: now, hello });
        }
        // Back with the old version: the confirmation may still be up (the link only blinked), or was refused.
        match client.firmware().await.map(|s| s.install) {
            Ok(InstallState::Asked) => continue,
            Ok(InstallState::Declined) => {
                return Ok(InstallReport { outcome: Outcome::Declined, version: now, hello: Some(open) });
            }
            _ => {
                let hello = client.hello().await.ok().or(Some(open));
                return Ok(InstallReport { outcome: Outcome::NotUpdated, version: now, hello });
            }
        }
    }
}

/// Waits for the Q2 to answer `hello` again: at its last address, else wherever discovery finds it.
async fn wait_back(
    client: &Arc<DeviceClient>,
    opts: &InstallOptions,
    cancel: &AtomicBool,
) -> Result<(Arc<DeviceClient>, Hello), FirmwareError> {
    let id = client.device_id().to_string();
    let started = Instant::now();
    let ask = |host: String| async move {
        tokio::time::timeout(Duration::from_secs(8), device::hello(&host)).await.ok().and_then(Result::ok)
    };
    loop {
        nap(opts.poll, cancel).await?;
        if let Some(h) = ask(client.host().to_string()).await
            && h.device_id == id
        {
            return Ok((client.clone(), h));
        }
        let found = match &opts.discovery {
            Discovery::Broadcast => device::discover(Duration::from_millis(1200)).await.unwrap_or_default(),
            Discovery::At(addrs) => device::discover_at(addrs, Duration::from_millis(600)).await.unwrap_or_default(),
            Discovery::Off => vec![],
        };
        if let Some(f) = found.into_iter().find(|f| f.device_id == id)
            && let Some(h) = ask(f.host.clone()).await
            && h.device_id == id
        {
            let moved = DeviceClient::at(client.store().clone(), &id, &f.host)?;
            return Ok((Arc::new(moved), h));
        }
        if started.elapsed() > opts.back_timeout {
            return Err(FirmwareError::NotBack { minutes: opts.back_timeout.as_secs() / 60 });
        }
    }
}
