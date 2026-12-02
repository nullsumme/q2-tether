//! Q2-Tether's updates (tether_core::update): the update channel and "Update automatically" are in the settings; at
//! start and every 6 hours a newer build of the running build's channel is downloaded and checked in the background,
//! then offered as "Restart to Update" (`update:state`). Without a restart it is swapped in when the app quits. A
//! switch of channel, or any build for a local build, waits for the user's Install.

use std::path::PathBuf;
use std::sync::Mutex;
use std::sync::atomic::AtomicBool;
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager};
use tether_core::update::{self, Build, Channel, Offer};
use tether_core::{Error, Result};

use crate::state::AppState;

const EVERY: Duration = Duration::from_secs(6 * 3600);
const FIRST: Duration = Duration::from_secs(20);

/// The running build, as the workflows built it.
pub fn this_build() -> Build {
    Build::new(env!("CARGO_PKG_VERSION"), option_env!("TETHER_CHANNEL"), option_env!("TETHER_BUILD"))
}

/// What the settings sheet shows (`update:state`).
#[derive(Clone, Debug, Serialize)]
#[serde(tag = "phase", rename_all = "snake_case")]
pub enum UpdateState {
    Idle,
    Checking,
    /// The channel's newest build is this one.
    Latest,
    /// Offered, waiting for the user's Install (a switch of channel, or for a local build).
    Found {
        offer: Offer,
    },
    Downloading {
        offer: Offer,
        got: u64,
    },
    /// Downloaded and checked: installed at the restart or the quit.
    Ready {
        offer: Offer,
    },
    Failed {
        why: String,
    },
}

pub struct Updater {
    pub build: Build,
    /// Where this copy lives, or why it can't update itself.
    pub target: std::result::Result<PathBuf, String>,
    state: Mutex<UpdateState>,
    staged: Mutex<Option<PathBuf>>,
    http: reqwest::Client,
    cancel: AtomicBool,
}

impl Updater {
    pub fn new() -> Updater {
        update::clean_up();
        let http = reqwest::Client::builder()
            .user_agent(concat!("Q2-Tether/", env!("CARGO_PKG_VERSION")))
            .connect_timeout(Duration::from_secs(15))
            .build()
            .unwrap_or_default();
        Updater {
            build: this_build(),
            target: update::installed_at().map_err(|e| e.to_string()),
            state: Mutex::new(UpdateState::Idle),
            staged: Mutex::new(None),
            http,
            cancel: AtomicBool::new(false),
        }
    }

    pub fn state(&self) -> UpdateState {
        self.state.lock().unwrap().clone()
    }

    fn set(&self, app: &AppHandle, s: UpdateState) {
        *self.state.lock().unwrap() = s.clone();
        let _ = app.emit("update:state", s);
    }

    fn busy(&self) -> bool {
        matches!(*self.state.lock().unwrap(), UpdateState::Checking | UpdateState::Downloading { .. })
    }

    fn ready_for(&self, offer: &Offer) -> bool {
        matches!(&*self.state.lock().unwrap(), UpdateState::Ready { offer: o } if o.sha256 == offer.sha256)
    }

    /// Asks `channel`'s manifest; a newer build of our own channel is downloaded at once, any other offer waits for
    /// [`Updater::install`].
    pub async fn check(&self, app: &AppHandle, channel: Channel) -> UpdateState {
        if let Err(why) = &self.target {
            let s = UpdateState::Failed { why: format!("This copy doesn't update itself: {why}") };
            self.set(app, s.clone());
            return s;
        }
        if self.busy() {
            return self.state();
        }
        let before = self.state();
        self.set(app, UpdateState::Checking);
        let platform = update::platform().unwrap_or("none");
        let found = async {
            let json = update::fetch(&self.http, update::UPDATE_BASE, channel).await?;
            update::offer(&json, channel, &self.build, platform)
        }
        .await;
        match found {
            Err(e) => self.set(app, UpdateState::Failed { why: why(&e) }),
            Ok(None) => {
                *self.staged.lock().unwrap() = None;
                self.set(app, UpdateState::Latest);
            }
            Ok(Some(offer)) => {
                if let UpdateState::Ready { offer: o } = &before
                    && o.sha256 == offer.sha256
                {
                    self.set(app, before.clone());
                } else if offer.automatic {
                    self.download(app, offer).await;
                } else {
                    *self.staged.lock().unwrap() = None;
                    self.set(app, UpdateState::Found { offer });
                }
            }
        }
        self.state()
    }

    /// Downloads the offer the sheet shows (Install).
    pub async fn install(&self, app: &AppHandle) -> UpdateState {
        let offer = match self.state() {
            UpdateState::Found { offer } => offer,
            s => return s,
        };
        self.download(app, offer).await;
        self.state()
    }

    async fn download(&self, app: &AppHandle, offer: Offer) {
        if self.ready_for(&offer) {
            return;
        }
        self.cancel.store(false, std::sync::atomic::Ordering::Relaxed);
        self.set(app, UpdateState::Downloading { offer: offer.clone(), got: 0 });
        let dir = app.state::<AppState>().data_dir.join("update");
        let last = Mutex::new(0u64);
        let progress = |got: u64, total: u64| {
            // About every 1% (and the end), not on every chunk.
            let mut l = last.lock().unwrap();
            if got == total || got - *l >= total / 100 {
                *l = got;
                self.set(app, UpdateState::Downloading { offer: offer.clone(), got });
            }
        };
        match update::download(&self.http, &offer, &dir, progress, &self.cancel).await {
            Ok(path) => {
                *self.staged.lock().unwrap() = Some(path);
                self.set(app, UpdateState::Ready { offer });
            }
            Err(e) => self.set(app, UpdateState::Failed { why: why(&e) }),
        }
    }

    /// Swaps the downloaded build in (at the restart or the quit); `false` when there is none.
    pub fn apply(&self) -> Result<bool> {
        let Some(file) = self.staged.lock().unwrap().take() else { return Ok(false) };
        let target = self.target.clone().map_err(Error::Invalid)?;
        update::apply(&file, &target)?;
        let _ = std::fs::remove_file(&file);
        Ok(true)
    }

    /// Restart to Update: swap it in, start the new build once this one is gone, quit.
    pub fn restart(&self, app: &AppHandle) -> Result<()> {
        if !self.apply()? {
            return Err(Error::Invalid("no update is downloaded".into()));
        }
        update::relaunch(self.target.as_ref().map_err(|e| Error::Invalid(e.clone()))?)?;
        app.exit(0);
        Ok(())
    }
}

fn why(e: &Error) -> String {
    match e {
        Error::Http(_) => "Can't reach the update server".into(),
        e => e.to_string(),
    }
}

/// The background checks: shortly after start, then every 6 hours, while "Update automatically" is on and the
/// chosen channel is the one this build came from (a switch waits for the user).
pub fn spawn(app: AppHandle) {
    tauri::async_runtime::spawn(async move {
        tokio::time::sleep(FIRST).await;
        loop {
            let up = app.state::<Updater>();
            let settings = app.state::<AppState>().settings().unwrap_or_default();
            let own = up.build.channel == Some(settings.update_channel);
            if settings.auto_update && own && up.target.is_ok() {
                up.check(&app, settings.update_channel).await;
            }
            tokio::time::sleep(EVERY).await;
        }
    });
}
