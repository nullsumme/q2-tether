# Tether Companion

A desktop music manager and player for a Shanling Q2 running the Tether firmware
([nullsumme/q2-tether](https://github.com/nullsumme/q2-tether)). macOS first; Windows and Linux later.

- **Library:** add folders; the app indexes your files where they are and never moves or rewrites them.
- **On the Q2:** switch albums, playlists and podcasts on or off for the Q2; a sync shows its plan, then copies the
  original files over Wi-Fi (or USB for big loads) and removes what you switched off.
- **Podcasts:** subscribe to feeds, with per-show rules for what goes to the Q2 and what leaves once played.
- **Player:** plays the library and downloaded episodes on the desktop: FLAC, ALAC, AAC, MP3, Vorbis, Opus, WAV and
  AIFF, gapless within an album, on the output device of your choice; plays count the same as plays on the Q2.

## Layout

- `core/` (`tether-core`): the Rust core, no UI code. `device` (the Q2 link: discovery, pairing, signed calls,
  resumable uploads), `library` (folders, scanning, SQLite, selections, M3U), `podcasts` (feeds, downloads, rules),
  `sync` (card paths, planner, Wi-Fi and USB targets, executor, journal import), `player` (symphonia decoding,
  queue, resampling, cpal output on its own thread).
- `fake-q2/`: a fake Q2 written from `docs/protocol.md` alone, over a folder as its card. The core's integration
  tests run against it; run it standalone to work on the app without a device.
- `app/`: the Tauri 2 app: `app/src-tauri` (Rust shell around `core`) and `app/ui` (Vite + Svelte 5 + TypeScript).
- `docs/protocol.md`: how the app and the Q2 talk. The Q2 side lives in the firmware repo.
- `docs/app-api.md`: the Tauri commands and events the UI builds on.

## Building

Needs Rust 1.92+ and Node 20+.

```sh
cd app && npm install && npm run tauri dev
```

Tests: `cargo test --workspace` (they start fake Q2s and local feed servers on 127.0.0.1; the player's run on a null
output, so no sound card is needed). On Linux, cpal needs the ALSA headers (`libasound2-dev`).

Try the player on this computer's output: `cargo run -p tether-core --example play -- [--from S] [--secs N] <file>...`.

## Without a Q2

```sh
cargo run -p fake-q2 -- --card /tmp/fake-card
```

The fake listens on 7474 (discovery on UDP 7475) like a Q2, prints the pairing code when the app pairs (also at
`GET http://127.0.0.1:7474/_fake/pairing`), and takes journal events at `POST /_fake/journal`, e.g.
`curl -d '{"type":"played","path":"Podcasts/Show/001 Ep.mp3"}' http://127.0.0.1:7474/_fake/journal`. The card
folder doubles as a mounted USB card. A firmware install waits on the fake's confirmation until
`curl -d '{"answer":"ok"}' http://127.0.0.1:7474/_fake/firmware` (or `"cancel"`, or `--firmware-auto ok`), then the
fake drops the link for a few seconds and comes back with the uploaded version. `--help` lists the options (port,
name, capacity, firmware version, battery).
