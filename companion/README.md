# Tether Companion

A desktop music manager and player for a Shanling Q2 running the Tether firmware
([nullsumme/q2-tether](https://github.com/nullsumme/q2-tether)). macOS first; Windows and Linux later.

- **Library:** add folders; the app indexes your files where they are and never moves or rewrites them.
- **On the Q2:** switch albums, playlists and podcasts on or off for the Q2; a sync shows its plan, then copies the
  original files over Wi-Fi (or USB for big loads) and removes what you switched off.
- **Podcasts:** subscribe to feeds, with per-show rules for what goes to the Q2 and what leaves once played.
- **Player:** plays the library on the desktop.

## Layout

- `core/`: the Rust core (library index, podcasts, sync planner, the Q2 link). No UI code.
- `app/`: the Tauri app: `app/src-tauri` (Rust shell around `core`) and `app/ui` (the web UI).
- `docs/protocol.md`: how the app and the Q2 talk. The Q2 side lives in the firmware repo.

## Building

Needs Rust (stable) and Node 20+.

```sh
cd app && npm install && npm run tauri dev
```

Tests: `cargo test --workspace`.
