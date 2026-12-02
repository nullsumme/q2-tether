<p align="center">
  <img src=".github/readme/logo.svg" alt="Tether" width="300">
</p>

<p align="center"><strong>A calmer firmware for the Shanling Q2, and a desktop app that fills it.</strong></p>

<p align="center">Your music stays on your computer. You choose what goes on the player. It syncs over Wi-Fi.</p>

<p align="center">
  <img alt="Shanling Q2" src="https://img.shields.io/badge/player-Shanling%20Q2-FF7D3B?style=flat-square">
  <img alt="Companion: macOS, Windows" src="https://img.shields.io/badge/companion-macOS%20%7C%20Windows-1B0E05?style=flat-square">
  <img alt="Tauri 2" src="https://img.shields.io/badge/Tauri-2-24C8DB?style=flat-square&logo=tauri&logoColor=white">
  <img alt="Rust" src="https://img.shields.io/badge/Rust-2024-CE422B?style=flat-square&logo=rust&logoColor=white">
  <img alt="Svelte 5" src="https://img.shields.io/badge/Svelte-5-FF3E00?style=flat-square&logo=svelte&logoColor=white">
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-blue?style=flat-square"></a>
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#on-the-player">On the player</a> ·
  <a href="#on-your-computer">On your computer</a> ·
  <a href="#install">Install</a> ·
  <a href="#build-from-source">Build</a> ·
  <a href="#faq">FAQ</a>
</p>

> [!WARNING]
> **Tether is still under heavy development.** Things change often, and some may break. The companion app and the
> whole development setup (build, emulator, tests) are made for **macOS** for now. The Windows version of the app is
> new and less tested; a Linux version is coming.

<p align="center">
  <img src=".github/readme/hero.png" alt="The Q2-Tether app showing an album library, with a Shanling Q2 running Tether in front of it" width="100%">
</p>

---

## What is Tether?

Tether is two things that work together:

- **Tether firmware** replaces the look and much of the behaviour of the Shanling Q2's stock firmware (V1.36). You
  get a single clean design made for the Q2's round-cornered glass, a split Home screen, Cover Flow, synced lyrics,
  podcasts that remember where you stopped, and many small fixes. Sound and hardware support stay Shanling's.
- **Q2-Tether**, the companion app, reads the music folders on your computer and puts the albums, playlists and
  podcast episodes you pick on the Q2, over your home Wi-Fi. What you play on the Q2 comes back to the app.

You can use the firmware on its own, like any player you copy music onto. The companion is what makes it effortless.

## Features

<table>
<tr>
<td width="50%" valign="top">

### 🎧 On the Q2

- **Split Home**: the menu on the left, a live card on the right with your album art, what's playing, new
  podcast episodes or the setting you're about to open
- **Cover Flow** through your albums, cover by cover
- **Now Playing** with large art, **synced lyrics** from `.lrc` files and a **visualizer** page with six styles
- **Podcasts** from folders on the card: newest first, the place you stopped kept per episode, chapters
- **Quick Settings** with a swipe down: Bluetooth, gain, Wi-Fi, sync, brightness and volume
- **Settings** in six clear groups: Sound, Library, Display, Controls, Connections, System
- **Gapless playback, crossfade**, a parametric EQ, Night Shift and a lock screen *At a Glance*
- **Smart Wi-Fi** keeps the radio off while nothing needs it; **Set Up from Phone** joins a network from your
  phone's browser with a QR code
- Missing lyrics and covers found online from Now Playing's **⋯** menu (LRCLIB, Cover Art Archive, iTunes)

</td>
<td width="50%" valign="top">

### 💻 On your computer

- **Plays your files where they are**: nothing is moved, renamed or converted, and the Q2 gets the originals
- **Pick what goes on the Q2**: switch an album, a playlist or a show on, and the next sync carries it
- **Syncs over Wi-Fi** when the Q2 is charging nearby, or over **USB** for big batches
- **A plan before anything moves**: see what arrives and what leaves, and nothing is removed without asking
- **Podcasts**: subscribe by feed address, keep the latest episodes on the Q2, drop played ones automatically
- **Comes back from the Q2**: plays, hearts and podcast positions land in the app
- **Firmware updates** installed from the app, confirmed on the player
- **Private by design**: it finds the Q2 on your local network and pairs with a six-digit code. Nothing goes
  through the internet

</td>
</tr>
</table>

## On the player

<table>
  <tr>
    <td align="center"><img src=".github/readme/q2-home.png" alt="Home with Now Playing selected" width="260"><br><sub><b>Home</b>: the menu and a live card</sub></td>
    <td align="center"><img src=".github/readme/q2-cover-flow.png" alt="Cover Flow" width="260"><br><sub><b>Cover Flow</b></sub></td>
    <td align="center"><img src=".github/readme/q2-now-playing.png" alt="Now Playing" width="260"><br><sub><b>Now Playing</b></sub></td>
  </tr>
  <tr>
    <td align="center"><img src=".github/readme/q2-lyrics.png" alt="Synced lyrics" width="260"><br><sub><b>Synced lyrics</b></sub></td>
    <td align="center"><img src=".github/readme/q2-quick-settings.png" alt="Quick Settings" width="260"><br><sub><b>Quick Settings</b>, a swipe down away</sub></td>
    <td align="center"><img src=".github/readme/q2-home-library.png" alt="Home with Library selected" width="260"><br><sub><b>Library</b> at a glance</sub></td>
  </tr>
  <tr>
    <td align="center"><img src=".github/readme/q2-albums.png" alt="Albums list" width="260"><br><sub><b>Albums</b></sub></td>
    <td align="center"><img src=".github/readme/q2-podcast.png" alt="A podcast show" width="260"><br><sub><b>Podcasts</b>, newest first</sub></td>
    <td align="center"><img src=".github/readme/q2-settings.png" alt="Settings" width="260"><br><sub><b>Settings</b> in six groups</sub></td>
  </tr>
</table>

<p align="center">
  <img src=".github/readme/player-cover-flow.png" alt="A Shanling Q2 showing Cover Flow" width="220">
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src=".github/readme/q2-boot.png" alt="The Tether boot screen" width="300">
</p>

## On your computer

<p align="center">
  <img src=".github/readme/companion-device.png" alt="The Q2's page in Q2-Tether: card usage, the next sync's plan, what was played on the Q2 and firmware" width="100%">
  <br><sub><b>Your Q2 at a glance</b>: what's on the card, what the next sync will do, what you played on the go, and its firmware</sub>
</p>

<p align="center">
  <img src=".github/readme/companion-podcasts.png" alt="Podcasts in Q2-Tether: a show with its episodes and their state on the Q2" width="100%">
  <br><sub><b>Podcasts</b>: choose how many episodes ride along and what happens once they're played</sub>
</p>

### How a sync works

```mermaid
flowchart LR
    A["🎵 Music folders<br>on your computer"] --> B["Q2-Tether<br>library + your choices"]
    P["🎙️ Podcast feeds"] --> B
    B -- "the plan: what arrives,<br>what leaves" --> Q["Shanling Q2<br>running Tether"]
    Q -- "plays, hearts,<br>podcast positions" --> B
```

The app owns the plan, the Q2 reports what it has and what happened on it. When the Q2 charges on your Wi-Fi it
checks in once an hour, or straight away when you tap **Sync** in its Quick Settings. The app finds it, sends what
changed and reads back what you did. The full contract is in [protocol.md](protocol.md).

## Install

> [!WARNING]
> Tether is unofficial firmware and comes without any warranty. Installing it is at your own risk. Keep the Q2
> charged (or on the charger) while it updates and don't switch it off.

### Firmware

Download `update.tar` from the newest **Tether firmware** release on the
[releases page](https://github.com/nullsumme/q2-tether/releases), or build it yourself (see
[Build from source](#build-from-source)).

1. Copy `update.tar` to the **root** of the Q2's microSD card.
2. Put the card in the Q2 and open **Settings › System › System Update › TF card update**.
3. Wait until the Q2 restarts with the Tether logo.

Updating keeps your settings. Once Tether runs, the Q2 updates itself: **Settings › System › System Update** shows
the installed version; pick a **Channel** (Stable: releases; Development: the newest build of main, for testing)
and choose **Check for Updates** while on Wi-Fi. A newer firmware downloads to the card and installs after you
confirm. The companion can install firmware too: **Device › Install firmware…**, then confirm on the Q2.

Firmware and app have version numbers of their own and are released separately. They work together whenever they
speak the same link protocol, whose number the app shows in its sidebar and on the device page (see
[protocol.md](protocol.md#versioning)).

### Companion

The companion runs on macOS and Windows. Get it from the newest **Q2-Tether** release on the
[releases page](https://github.com/nullsumme/q2-tether/releases):

- **macOS:** download `Q2-Tether-<version>-macos.zip`, unzip it and move `Q2-Tether.app` to `/Applications`. It isn't
  notarized by Apple yet, so the first time macOS refuses to open it: open **System Settings › Privacy & Security**
  and choose **Open Anyway**.
- **Windows 10 or 11:** download `Q2-Tether-<version>-windows-x64.exe` and run it; there's nothing to install. It isn't
  signed yet, so SmartScreen warns the first time: choose **More info › Run anyway**. Your Wi-Fi should be a
  **Private network** in Windows' settings, or the app may not find the Q2.

1. Open Q2-Tether and add the folders your music lives in.
2. On the Q2, turn on Wi-Fi and open **Quick Settings › Sync**.
3. In the app choose **Pair a Q2…** and type the six-digit code the Q2 shows.
4. Switch on the albums, playlists and shows you want on the Q2, then **Sync now**.

## Build from source

<details open>
<summary><b>Firmware</b> (macOS, runs in a Lima VM)</summary>

The firmware is built from Shanling's stock V1.36 image, which is not in this repository. Download
`Q2 Firmware V1.36.zip` from [Shanling](https://en.shanling.com/download/150) and put it in `stock/` next to this
repository (`../stock/`).

```sh
dev/build-firmware.sh            # development build -> ../builds/tether-dev/update.tar
dev/build-firmware.sh release    # release build     -> ../builds/tether-release/update.tar
```

The script starts the `q2` [Lima](https://lima-vm.io) VM (see `dev/lima/`), which holds the toolchain.
</details>

<details>
<summary><b>Companion</b> (Rust 1.92+, Node.js)</summary>

```sh
cd companion
cargo test --workspace
cd app && npm ci
npx tauri dev                    # run it while developing
npx tauri build --bundles app    # build Q2-Tether.app
```

`companion/fake-q2` is a stand-in Q2 for developing the app without a player:
`cargo run -p fake-q2 -- --card /tmp/fake-card`.
</details>

<details>
<summary><b>Emulator</b></summary>

The emulator runs the real firmware under QEMU inside the Lima VM and shows its screen in Screen Sharing:

```sh
dev/q2.sh ../builds/tether-dev/update.tar
```
</details>

### Repository layout

| Folder        | What's inside                                                                          |
| ------------- | -------------------------------------------------------------------------------------- |
| `firmware/`   | The Q2 image: C and MIPS patches into Shanling's V1.36 firmware, its build and tests   |
| `companion/`  | The desktop app (Tauri: Rust core, Svelte UI) that syncs music and podcasts to the Q2  |
| `emulator/`   | The Q2 emulator: runs the real firmware under QEMU, in a Linux VM on macOS             |
| `design/`     | HTML mocks and the screen spec for the firmware and the companion                      |
| `dev/`        | The Lima VM, the emulator window, the firmware build and the test runner               |
| `protocol.md` | The link between the companion and the Q2                                              |

## FAQ

<details>
<summary><b>Does Tether change how the Q2 sounds?</b></summary>

No. Decoding, the DAC and the amplifier are Shanling's. Tether adds gapless MP3 and FLAC, crossfade and a parametric
EQ, all of which you can leave off.
</details>

<details>
<summary><b>Can I go back to the stock firmware?</b></summary>

Yes. Install Shanling's own firmware from the card, the way Shanling describes for its updates.
</details>

<details>
<summary><b>Do I need the companion?</b></summary>

No. Copy music to the card as usual and choose **Library › Update Library** on the Q2. The companion adds choosing,
syncing over Wi-Fi, podcasts and history.
</details>

<details>
<summary><b>Does the companion convert my files or upload anything?</b></summary>

No. It reads your folders, never writes into them, and sends the original files to the Q2 over your local network.
</details>

<details>
<summary><b>Linux?</b></summary>

Soon. The companion is built with Tauri, which runs on Linux too, and its tests already pass there, but no Linux
build is released yet.
</details>

## Credits

Tether stands on the shoulders of
[DiamondBond/q2-pod](https://github.com/DiamondBond/q2-pod), the firmware it grew from (its last state with all of
its features is tag `q2pod-base`), and [lampsonlnguyen/q2-emulation](https://github.com/lampsonlnguyen/q2-emulation),
the emulator that made fast iteration possible. Lyrics come from [LRCLIB](https://lrclib.net), covers from the
[Cover Art Archive](https://coverartarchive.org).

## License

[GPL-3.0](LICENSE), like the projects it builds on.

The Shanling firmware included in release images (`update.tar`) remains Shanling's: releases are built from its
official V1.36 download, unchanged except for Tether's patches. Tether is an independent project and not affiliated
with or endorsed by Shanling. "Shanling" and "Q2" are
trademarks of their owner. The albums, artists and shows in the screenshots are made up for this page.
