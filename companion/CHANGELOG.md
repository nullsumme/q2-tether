# Q2-Tether changelog

Each release's section becomes its GitHub release notes (tag `app-vX.Y.Z`). When a change people will notice lands, add
a line under `## Unreleased` at the top (start that section if it isn't there); `dev/release.sh app X.Y.Z` renames it
to the version.

## Unreleased

- Podcast feeds with empty iTunes fields (such as ZEIT's "Was jetzt?") can be subscribed to; they used to fail with
  "missing text".

## 0.1.0

- First release of Q2-Tether, the companion app for Tether on the Shanling Q2, for macOS and Windows 10 and 11 (a
  single portable `.exe`, nothing to install).
- Pick albums, playlists and podcast shows for the Q2 and sync them over Wi-Fi or USB, see plays, hearts and podcast
  positions come back, and install firmware updates from the app.
- Speaks link protocol 1: works with every Tether firmware that does.
