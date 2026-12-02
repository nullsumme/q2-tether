# Tether firmware changelog

Each release's section becomes its GitHub release notes (tag `fw-vX.Y.Z`). When a change people will notice lands, add
a line under `## Unreleased` at the top (start that section if it isn't there); `dev/release.sh firmware X.Y.Z` renames
it to the version.

## Unreleased

- The Q2 is reachable by Q2-Tether whenever its Wi-Fi is connected: the Sync tile is gone from Quick Settings,
  and Wi-Fi takes its row.
- Smart Wi-Fi (Power) and Quick Settings' Stay Online are gone: Wi-Fi stays on while it is switched on.
- Podcasts are named by their episodes' album tag, so a show called "Was jetzt?" no longer shows as "Was jetzt_".

## 0.1.0

- First release of Tether, firmware for the Shanling Q2 built on Shanling's V1.36.
- Split Home, Cover Flow, Now Playing with synced lyrics and a visualizer, Podcasts with chapters and the place you
  stopped, Quick Settings, Settings in six groups, gapless playback and crossfade, Smart Wi-Fi and Set Up from Phone.
- Software Update in Settings > System: the installed version, a Stable or Development channel, and Check for Updates,
  which downloads a newer firmware over Wi-Fi and installs it.
- Works with Q2-Tether, the companion app, over link protocol 1: albums, playlists and podcasts synced over Wi-Fi or
  USB, plays, hearts and podcast positions sent back, firmware installed from the app.
