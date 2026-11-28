//! The desktop's record of paired Q2s: `devices.json` in the app's data folder, written atomically on every
//! change. It holds each Q2's token and the request seq, which must survive a crash: the seq is saved before
//! the request that uses it goes out.

use std::path::{Path, PathBuf};
use std::sync::Mutex;

use serde::{Deserialize, Serialize};

use super::error::Result;

/// A Q2 this desktop is paired with.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct PairedDevice {
    pub device_id: String,
    pub name: String,
    /// The pairing token, 64 hex characters.
    pub token: String,
    /// The last request seq used with this Q2.
    pub seq: u64,
    /// The last address it answered on, `host:port`.
    pub host: String,
    /// Unix seconds.
    pub paired_at: i64,
    /// The last journal seq imported.
    #[serde(default)]
    pub journal_seen: u64,
}

#[derive(Default, Serialize, Deserialize)]
struct Data {
    client_id: String,
    devices: Vec<PairedDevice>,
}

/// Paired devices plus this desktop's client id (one per installation).
pub struct DeviceStore {
    path: PathBuf,
    data: Mutex<Data>,
}

impl DeviceStore {
    /// Opens (or creates) the store at `path`.
    pub fn open(path: impl AsRef<Path>) -> Result<DeviceStore> {
        let path = path.as_ref().to_path_buf();
        let mut data: Data = match std::fs::read(&path) {
            Ok(b) => serde_json::from_slice(&b).map_err(std::io::Error::other)?,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Data::default(),
            Err(e) => return Err(e.into()),
        };
        let fresh = data.client_id.is_empty();
        if fresh {
            data.client_id = uuid::Uuid::new_v4().to_string();
        }
        let store = DeviceStore { path, data: Mutex::new(data) };
        if fresh {
            store.save(&store.lock())?;
        }
        Ok(store)
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, Data> {
        self.data.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn save(&self, data: &Data) -> Result<()> {
        if let Some(dir) = self.path.parent() {
            std::fs::create_dir_all(dir)?;
        }
        crate::fsutil::write_atomic(&self.path, &serde_json::to_vec_pretty(data).map_err(std::io::Error::other)?)?;
        Ok(())
    }

    fn update<T>(&self, f: impl FnOnce(&mut Data) -> T) -> Result<T> {
        let mut d = self.lock();
        let out = f(&mut d);
        self.save(&d)?;
        Ok(out)
    }

    pub fn client_id(&self) -> String {
        self.lock().client_id.clone()
    }

    pub fn devices(&self) -> Vec<PairedDevice> {
        self.lock().devices.clone()
    }

    pub fn get(&self, device_id: &str) -> Option<PairedDevice> {
        self.lock().devices.iter().find(|d| d.device_id == device_id).cloned()
    }

    /// Adds a device or replaces the one with the same id.
    pub fn put(&self, device: PairedDevice) -> Result<()> {
        self.update(|d| {
            d.devices.retain(|x| x.device_id != device.device_id);
            d.devices.push(device);
        })
    }

    pub fn remove(&self, device_id: &str) -> Result<()> {
        self.update(|d| d.devices.retain(|x| x.device_id != device_id))
    }

    /// Raises the device's seq by one, saves it, and returns it.
    pub fn next_seq(&self, device_id: &str) -> Result<u64> {
        self.modify(device_id, |dev| {
            dev.seq += 1;
            dev.seq
        })
    }

    /// Changes one device's record; `NotPaired` if there is none.
    pub fn modify<T>(&self, device_id: &str, f: impl FnOnce(&mut PairedDevice) -> T) -> Result<T> {
        let mut d = self.lock();
        let dev = d
            .devices
            .iter_mut()
            .find(|x| x.device_id == device_id)
            .ok_or_else(|| super::DeviceError::NotPaired(device_id.into()))?;
        let out = f(dev);
        self.save(&d)?;
        Ok(out)
    }
}
