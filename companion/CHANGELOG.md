# Q2-Tether changelog

Each release's section becomes its GitHub release notes (tag `app-vX.Y.Z`). When a change people will notice lands, add
a line under `## Unreleased` at the top (start that section if it isn't there); `dev/release.sh app X.Y.Z` renames it
to the version.

## Unreleased

- A sync's list is now a queue of every song still to go, in the order they are sent, the one going over on top;
  what already arrived folds into one line beneath it. Before, it only showed what had started.
- What you switch on or off while a sync runs joins that sync: its songs show in the queue at once and go over
  right after the song in flight (or leave the queue), instead of waiting for a second sync.
- Pairing a Q2 closes the pairing sheet again: a Q2's history could hold the same event twice (a plan and a sync
  took the journal at once), which stopped the Device page from showing and left the sheet stuck open. Events now
  go in once, and the doubles already logged are removed.
- A USB sync sends again what was deleted from the card by hand, instead of counting it as still there.

## 1.0.0

- Q2-Tether updates itself: **Settings** (⌘, or Ctrl+, or the bottom of the sidebar) picks the update channel, Stable
  or Development, like the Q2's Software Update. A newer build of your channel downloads in the background, checked
  against the channel's SHA-256, and goes in when you choose **Restart to Update** or quit. Switching channel offers
  the other channel's build to install. Builds before this one (0.1.0) don't update themselves: install this one by
  hand once.
- Sync is direct: whatever you switch on or off goes to the Q2 (or leaves it) right away whenever it is on your
  Wi-Fi, removals included. "Sync now" and the "Sync automatically" and "Ask before removing" settings are gone;
  over USB you still press "Sync over USB".
- Podcast episodes play straight away, streamed when they aren't on this computer; the Download and Delete the
  download buttons are gone. Episodes your rules put on the Q2 are fetched and sent by the sync.
- Podcast feeds with empty iTunes fields (such as ZEIT's "Was jetzt?") can be subscribed to; they used to fail with
  "missing text".
- Podcast episodes carry their feed's title, show and author in their tags, so the Q2 shows those instead of whatever
  the file came with ("WJ_12_01_26UPDATE"). Episodes already on the Q2 are sent again once.

## 0.1.0

- First release of Q2-Tether, the companion app for Tether on the Shanling Q2, for macOS and Windows 10 and 11 (a
  single portable `.exe`, nothing to install).
- Pick albums, playlists and podcast shows for the Q2 and sync them over Wi-Fi or USB, see plays, hearts and podcast
  positions come back, and install firmware updates from the app.
- Speaks link protocol 1: works with every Tether firmware that does.
