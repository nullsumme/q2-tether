//! A firmware onto a card mounted over USB: `update.tar` at the card's root, written under a temp name, synced and
//! renamed. The user then ejects the drive and picks System Update → TF card update on the Q2.

use std::io::{Read, Write};
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};

use sha2::{Digest, Sha256};

use super::{CARD_PATH, FirmwareError, FirmwareFile};

/// Checks the `update.tar` at `file` and copies it to `root`'s `update.tar` (replacing one that is there).
/// `progress` gets the bytes written.
pub fn copy_to_card(
    root: &Path,
    file: &Path,
    progress: &mut dyn FnMut(u64),
    cancel: &AtomicBool,
) -> Result<FirmwareFile, FirmwareError> {
    let fw = super::check(file)?;
    if !root.is_dir() {
        return Err(FirmwareError::BadFile(format!("{} isn't a mounted card.", root.display())));
    }
    let dest = root.join(CARD_PATH);
    let replaced = std::fs::metadata(&dest).map(|m| m.len()).unwrap_or(0);
    if let Ok(free) = fs4::available_space(root)
        && free + replaced < fw.room()
    {
        return Err(FirmwareError::NoSpace { need: fw.room() });
    }
    let tmp = root.join(".update.tar.tether-part");
    let result = (|| -> Result<(), FirmwareError> {
        let mut src = std::fs::File::open(file)?;
        let mut out = std::fs::File::create(&tmp)?;
        let mut sha = Sha256::new();
        let mut buf = vec![0u8; 1 << 20];
        let mut done = 0u64;
        loop {
            if cancel.load(Ordering::Relaxed) {
                return Err(FirmwareError::Cancelled);
            }
            let n = src.read(&mut buf)?;
            if n == 0 {
                break;
            }
            sha.update(&buf[..n]);
            out.write_all(&buf[..n])?;
            done += n as u64;
            progress(done);
        }
        out.sync_all()?;
        drop(out);
        if hex::encode(sha.finalize()) != fw.sha256 || done != fw.size {
            return Err(FirmwareError::BadFile(format!("{} changed while it was copied. Try again.", file.display())));
        }
        std::fs::rename(&tmp, &dest)?;
        // The rename reaches the card's directory before the user ejects it.
        #[cfg(unix)]
        std::fs::File::open(root)?.sync_all()?;
        Ok(())
    })();
    if result.is_err() {
        let _ = std::fs::remove_file(&tmp);
    }
    result.map(|()| fw)
}
