# App API: Tauri commands and events

What the web UI (`app/ui`) can call in the Rust shell (`app/src-tauri/src/commands.rs`) and the events it can
listen to. Every command is `invoke(name, args)` from `@tauri-apps/api/core`; **argument names and all payloads are
snake_case**. A failing command rejects with a string (the error message, ready to show). Integers are JSON numbers
(ids, bytes, Unix seconds).

```ts
import { invoke, convertFileSrc } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

const albums = await invoke<AlbumView[]>("library_albums");
await invoke("library_set_on_device", { item: { kind: "album", id: 12 }, on: true });
const unlisten = await listen<SyncProgress>("sync:progress", (e) => console.log(e.payload));
```

Images (`art` fields) are local file paths: show them with `convertFileSrc(path)` (the asset protocol is allowed for
the art cache and the library folders).

"The active Q2" is the device the library's on-device states refer to: `Settings.active_device`, else the first
paired Q2.

## Commands

### App and settings

| Command | Args | Returns |
|---|---|---|
| `app_info` | | `{version: string, data_dir: string, computer_name: string}` |
| `settings_get` | | `Settings` |
| `settings_set` | `settings: Settings` | `null` |

### Library

| Command | Args | Returns |
|---|---|---|
| `library_folders` | | `Folder[]` |
| `library_add_folder` | `path: string` | `Folder` (not scanned yet; call `library_scan`) |
| `library_remove_folder` | `id` | `null` (files stay where they are) |
| `library_scan` | `folder_id?: number` (all when absent) | `ScanReport`; emits `library:scan` |
| `library_albums` | | `AlbumView[]` (sorted by artist, year, title) |
| `library_album` | `id` | `AlbumDetail` |
| `library_artists` | | `Artist[]` (album artists) |
| `library_artist_albums` | `artist_id` | `AlbumView[]` |
| `library_tracks` | `filter?: TrackFilter` | `TrackView[]` |
| `library_playlists` | | `Playlist[]` |
| `library_playlist_create` | `name, track_ids: number[]` | `number` (the id) |
| `library_playlist_set_tracks` | `id, track_ids` | `null` |
| `library_playlist_rename` | `id, name` | `null` |
| `library_playlist_delete` | `id` | `null` |
| `library_import_m3u` | `path` | `{playlist_id: number, missing: string[]}` (importing the same file again replaces it) |
| `library_set_on_device` | `item: Item, on: boolean` | `null` |

### Podcasts

| Command | Args | Returns |
|---|---|---|
| `podcasts_shows` | | `Show[]` |
| `podcasts_subscribe` | `url, rules?: Rules` | `Show` (the existing one if already subscribed) |
| `podcasts_unsubscribe` | `show_id` | `null` (downloads deleted; what is on the Q2 leaves at the next sync) |
| `podcasts_episodes` | `show_id` | `EpisodeView[]` (newest first) |
| `podcasts_set_rules` | `show_id, rules: Rules` | `null` |
| `podcasts_refresh` | | `PodcastRefresh` (all feeds, then the download/delete rules) |
| `podcasts_download` | `episode_id` | `string` (the file); emits `podcasts:download` |
| `podcasts_delete_download` | `episode_id` | `null` |
| `podcasts_set_played` | `episode_id, played: boolean` | `null` |

### Devices and sync

| Command | Args | Returns |
|---|---|---|
| `devices_list` | | `DeviceView[]` (paired Q2s) |
| `devices_discover` | `timeout_ms?` (1500) | `Found[]` (Q2s answering the broadcast) |
| `devices_hello` | `host` (`host` or `host:port`) | `Hello` (check a typed address) |
| `devices_pair_start` | `host` | `PairingStarted`; the Q2 now shows a six-digit code |
| `devices_pair_finish` | `code` (spaces ignored) | `DeviceView`; wrong code rejects with a message containing `bad_code`, the fifth with `pairing_locked` |
| `devices_status` | `device_id` | `DeviceView` (looks now: last address, then discovery) |
| `devices_set_active` | `device_id` | `null` |
| `devices_forget` | `device_id` | `null` (unpairs on the Q2 too when reachable) |
| `devices_journal` | `device_id, limit?` (100) | `LogEntry[]` ("From Pocket", newest first) |
| `devices_usb_cards` | | `UsbCard[]` (mounted cards with a Tether manifest) |
| `devices_plan` | `target: TargetRef, options?: PlanOptions` | `Plan` (takes the journal first) |
| `devices_sync` | `target: TargetRef, options?: SyncOptions` | `SyncReport`; emits `sync:progress`. Without `options` removes happen unless `ask_before_removing` |
| `devices_sync_cancel` | `device_id` | `boolean` (false: no sync running) |

### Firmware

Installing a firmware (`docs/protocol.md`, Firmware). Only a Q2 whose `Hello.features` has `"firmware"` installs
from here; any Q2 takes one over USB.

| Command | Args | Returns |
|---|---|---|
| `firmware_check` | `path` | `FirmwareFile` (an `update.tar`, checked: its four members, model `Shanling Q2`, both MD5s, a five-character version); rejects with the reason in plain words |
| `firmware_install` | `device_id, path` | `InstallReport`; emits `firmware:progress`. Checks the file, refuses the installed version and a low battery (under 16 %, not charging), uploads it, asks the Q2, waits for the OK on its screen (polling every 2 s, up to 10 min), then for the Q2 to answer again after the flash (its address or discovery, up to 20 min). Rejects with the reason in plain words (`cancelled` after `firmware_install_cancel`) |
| `firmware_install_cancel` | `device_id` | `boolean` (false: none running); stops the upload, or the waiting: the Q2 then still asks, or still flashes |
| `firmware_copy_to_card` | `root, path` | `FirmwareFile`; the same checks, then `update.tar` at the root of the card mounted at `root` (temp name, synced, renamed); emits `firmware:progress` (`copying`). The user then ejects the card and picks System Update → TF card update on the Q2 |

A firmware install or card copy and a sync of the same Q2 exclude each other; the background loop leaves a Q2 alone
while a firmware install runs on it.

### Pickers

| Command | Args | Returns |
|---|---|---|
| `dialog_open` | `directory: boolean, title?, filters?: {name, extensions: string[]}[]` | `string \| null`; the system's open panel (a folder to add, an M3U file to import), `null` when cancelled |

### Player

The desktop player plays library tracks and downloaded episodes on this computer. Commands return at once; what
happens shows in `player:state`. Queue positions (`PlayerState.index`, `player_jump`'s `index`) are places in the
play order, the order `player_queue` lists (shuffled when shuffling); `start` of the `play_*` commands is an index
into the album, playlist or `track_ids` as given.

| Command | Args | Returns |
|---|---|---|
| `player_state` | | `PlayerState` (the latest, e.g. when a window opens) |
| `player_play_album` | `album_id, start?` | `null`; plays the album in track order from its `start`th track (default the first, a random one when shuffling) |
| `player_play_playlist` | `playlist_id, start?` | `null` |
| `player_play_tracks` | `track_ids: number[], start?` | `null` |
| `player_play_episode` | `episode_id` | `null`; a downloaded episode, from where it was left |
| `player_toggle` | | `null`; plays or pauses (stopped: plays the current entry) |
| `player_pause` / `player_resume` / `player_stop` | | `null` |
| `player_next` | | `null`; after the last entry: the first with repeat on, else stops |
| `player_previous` | | `null`; restarts the entry after 3 s, else the previous one (the last with repeat on) |
| `player_seek` | `seconds` | `null` |
| `player_set_volume` | `level` (0–1) | `null` (remembered) |
| `player_set_shuffle` | `on: boolean` | `null` (remembered; the current entry moves to the front) |
| `player_set_repeat` | `mode: Repeat` | `null` (remembered) |
| `player_jump` | `index` | `null`; plays that queue entry |
| `player_queue` | | `QueueView` (refetch when `queue_version` changes) |
| `player_devices` | | `OutputDevice[]` |
| `player_set_device` | `device_id: string \| null` | `null` (remembered; `null` follows the system default) |

Plays count where the Q2's do: a track counts once half of it (at most four minutes) has played, raising
`play_count` and `last_played`; an episode is marked played at its end and keeps its position when stopped.

A typical device page: `devices_list` → `devices_status(id)` → `devices_plan({via: "wifi", device_id})` shows the
plan → the user confirms → `devices_sync({target, options: {apply_removes: true}})`.

## Events

| Event | Payload | When |
|---|---|---|
| `library:scan` | `ScanProgress` | after each batch of files during `library_scan` |
| `podcasts:download` | `{episode_id: number, done: number, total: number \| null}` | during `podcasts_download` |
| `sync:progress` | `SyncProgress` | during any sync (also automatic ones) |
| `devices:status` | `{device_id: string, online: boolean, status: Status \| null}` | the background check, once a minute per paired Q2 |
| `firmware:progress` | `FirmwareProgress` | during `firmware_install` and `firmware_copy_to_card` |
| `player:state` | `PlayerState` | on every change, and four times a second while playing |

The background loop also syncs a paired Q2 that answers while charging when `sync_while_charging` is on (removes
held back when `ask_before_removing`), and refreshes podcasts every `podcast_refresh_hours`.

## Types

```ts
type Settings = {
  sync_while_charging: boolean;   // default true
  ask_before_removing: boolean;   // default true
  podcast_refresh_hours: number;  // default 6; 0 = by hand only
  active_device: string | null;
};

// ---- Library
type Item = { kind: "album" | "playlist" | "track"; id: number };
type OnDevice = "off" | "partial" | "on";               // what is selected for the Q2
type DeviceState = "on" | "adding" | "removing" | "off"; // selected vs. on the active Q2 now

type Folder = { id: number; path: string; tracks: number };
type ScanProgress = { folder: string; done: number; total: number };
type ScanReport = { added: number; updated: number; removed: number; unchanged: number; errors: [string, string][] };

type AlbumView = {
  id: number; title: string; artist_id: number; artist: string; year: number | null;
  art: string | null;           // file path, use convertFileSrc
  tracks: number; duration_ms: number; size: number;
  on_device: OnDevice;          // the album's "On Pocket" switch: on, partly (some tracks), off
  on_q2: number;                // its tracks on the active Q2 now (badge)
};
type Artist = { id: number; name: string; albums: number; tracks: number };
type TrackView = {
  id: number; path: string; album_id: number; artist_id: number;
  title: string; artist: string; album_artist: string | null; album: string;
  track_no: number | null; disc_no: number | null; disc_total: number | null; year: number | null; genre: string | null;
  duration_ms: number | null; format: string;   // file extension: "flac", "m4a", ...
  sample_rate: number | null; bit_depth: number | null; channels: number | null; size: number;
  art: string | null; play_count: number; favourite: boolean; last_played: number | null;
  wanted: boolean;              // selected for the Q2 (album on and not switched off, or itself, or via a playlist)
  device: DeviceState;
};
type AlbumDetail = { album: AlbumView; tracks: TrackView[] };
type Playlist = { id: number; name: string; source: string | null; tracks: number; on_device: boolean };
type TrackFilter = { album_id?: number; artist_id?: number; playlist_id?: number; search?: string; limit?: number };

// Selections: switching an album on or off clears its per-track switches; switching a track off inside an album
// that is on excludes it; a track in a playlist that is on is always wanted.

// ---- Podcasts
type Rules = {
  device: "latest_unplayed" | "latest" | "all_downloaded" | "none";  // "On Pocket"
  device_n: number;                                                  // N for latest / latest_unplayed (default 5)
  played: "remove" | "keep";                                         // "When played on Pocket"
  local: "download_new" | "stream_only" | "delete_after_days";       // "On this Mac"
  local_days: number;                                                // for delete_after_days (default 30)
};
type Show = {
  id: number; feed_url: string; title: string; author: string | null; description: string | null;
  image_url: string | null; link: string | null; last_checked: number | null;
  rules: Rules; episodes: number; unplayed: number; downloaded: number;
};
type EpisodeView = {
  id: number; show_id: number; guid: string; title: string; description: string | null;
  published: number | null; number: number | null; url: string; mime: string | null; duration_s: number | null;
  local_path: string | null; size: number | null; sha256: string | null;
  played: boolean; position: number | null;
  pinned: number;               // 1 kept on the Q2, -1 removed on the Q2, 0 rules decide
  device: DeviceState;
};
type PodcastRefresh = {
  new_episodes: number; failed: [number, string][];
  housekeeping: { downloaded: number[]; deleted: number[]; failed: [number, string][] };
};

// ---- Devices
type Status = {
  battery: number | null; charging: boolean;
  card: { present: boolean; total: number; free: number; managed: number };  // the storage bar
  playing: boolean; link: { via: string; idle_off_in: number | null };
  manifest_generation: number; journal_last: number;
};
type DeviceView = {
  device_id: string; name: string; host: string; paired_at: number;
  online: boolean; status: Status | null;   // live when online, else the last seen
  seen_at: number | null; synced_at: number | null; active: boolean; syncing: boolean;
};
type Found = { device_id: string; name: string; host: string; tether: number };
type Hello = {
  tether: number; device_id: string; name: string; model: string;
  firmware: string;             // "Tether 1.9.5 dev 44"
  version?: string | null;      // the updater identity, "V044i"; missing on an older Q2
  features?: string[];          // ["firmware"] when it installs firmware from here
  paired: boolean;
};
type PairingStarted = { host: string; device_id: string; name: string; expires_in: number; client_name: string };
type UsbCard = { root: string; device_id: string };
type LogEntry = {
  seq: number; at: number;
  event: "played" | "position" | "favourite" | "remove_request" | "keep_request" | "plays";
  path: string;                 // card path; a folder ends with "/"
  detail: string | null;        // seconds for position, "true"/"false" for favourite, the count for plays
  title: string | null;         // "Artist – Title", "Show – Episode", "Artist – Album" for a folder
};

// ---- Sync
type TargetRef = { via: "wifi"; device_id: string } | { via: "usb"; root: string };
type PlanOptions = { remove_untracked?: boolean };   // also remove managed files this library doesn't know
type SyncOptions = { apply_removes?: boolean; plan?: PlanOptions };  // apply_removes defaults to true when given
type Source = { kind: "track" | "episode" | "playlist"; id: number };
type PlanAdd = {
  path: string; kind: "music" | "podcast" | "playlist"; size: number; source: Source;
  title: string;                // "Artist – Title", "Show – Episode", playlist name
  group: string;                // "Artist – Album", the show, "Playlists"
  reason: string;               // "Album switched on", "In playlist Evening", "Track switched on",
                                // "Latest 5 unplayed", "Latest 5", "Downloaded", "Kept on the Q2", "Played, kept",
                                // "Playlist switched on", "Changed on this computer"
  replaces: boolean; needs_download: boolean;
};
type PlanRemove = {
  path: string; kind: "music" | "podcast" | "playlist"; size: number;
  title: string | null; group: string | null;
  reason: string;               // "Switched off", "Removed on the Q2", "Played on the Q2", "Not in the latest 5 unplayed",
                                // "No longer in the library", "Unsubscribed", "Playlist deleted", "Not in this library", ...
};
type Plan = {
  device_id: string; generation: number;
  adds: PlanAdd[]; removes: PlanRemove[];
  keep: number; keep_bytes: number; add_bytes: number; remove_bytes: number;
  free: number | null; fits: boolean;   // fits: adds fit after the removes, keeping 64 MB free
  untracked: string[];                  // managed files on the Q2 this library has no record of (left alone)
};
type SyncReport = {
  via: "wifi" | "usb"; journal_events: number;
  added: string[]; removed: string[]; failed: [string, string][]; bytes: number;
  removes_held: number;         // removes not done because apply_removes was false
  stopped: string | null;       // "Cancelled", "The Q2's card is full", "Lost the connection to the Q2", ...
};
type SyncProgress = { device_id: string; event: SyncEvent };
type SyncEvent =
  | { type: "journal"; events: number }
  | { type: "planned"; adds: number; removes: number; add_bytes: number; remove_bytes: number }
  | { type: "removing"; index: number; total: number; path: string }
  | { type: "downloading"; path: string; done: number; total: number | null }
  | { type: "uploading"; index: number; total: number; path: string; title: string; done: number; size: number;
      overall_done: number; overall_total: number }
  | { type: "uploaded"; path: string }
  | { type: "failed"; path: string; error: string }
  | { type: "committing" }
  | { type: "done"; report: SyncReport };
```

```ts
// ---- Firmware
type Flavor = "tether" | "stock" | "other";   // tether: V + 3 base-36 digits + digit or i (V044i, V1950);
                                              // stock: Shanling's (V1.36), after which the link and this app stop working
type FirmwareFile = { path: string; size: number; sha256: string; version: string; flavor: Flavor };
type Outcome =
  | "updated"                   // back with the new version
  | "declined"                  // Cancel on the Q2, or its own checks refused (its battery)
  | "not_updated"               // back, still with the old version
  | "no_link";                  // a stock firmware flashes: the Q2 won't answer again
type InstallReport = { outcome: Outcome; version: string | null; hello: Hello | null };  // version: what it runs now
type FirmwareProgress = { device_id: string; event: FirmwareEvent };   // a card copy: the card's device id (else its root)
type FirmwareEvent =
  | { type: "checked"; version: string; size: number; flavor: Flavor; installed: string | null }
  | { type: "uploading"; done: number; size: number }
  | { type: "confirm" }         // the Q2 shows its confirmation: "Confirm on your Q2"
  | { type: "installing" }      // the link is gone: the Q2 flashes (a few minutes), then Sync must be turned on
  | { type: "copying"; done: number; size: number }
  | { type: "done"; report: InstallReport };
```

```ts
// ---- Player
type Playable = { kind: "track" | "episode"; id: number };
type Repeat = "off" | "all" | "one";   // one: the entry repeats by itself; next/previous still move
type QueueEntry = {
  item: Playable; title: string;
  artist: string;               // the show for an episode
  album: string | null;
  art: string | null;           // file path (tracks), use convertFileSrc
  duration: number | null;      // seconds, from the library
  format: string;               // file extension: "flac", "m4a", ...
};
type NowPlaying = QueueEntry & {
  sample_rate: number | null;   // the file's, as decoded (null until it plays)
  channels: number | null;
};
type QueueView = { entries: QueueEntry[]; index: number | null };   // play order
type OutputDevice = { id: string; name: string; default: boolean };  // id: stable, "host:device"
type OutputInfo = { device: string; rate: number; channels: number }; // the open stream (files at other rates
                                                                      // are resampled to `rate`)
type PlayerState = {
  status: "stopped" | "playing" | "paused";
  index: number | null;         // the current entry in the queue (play order)
  now: NowPlaying | null;
  position: number;             // seconds into the current entry
  duration: number | null;
  volume: number;               // 0–1
  shuffle: boolean; repeat: Repeat;
  queue_len: number;
  queue_version: number;        // changes with the queue or its order
  device: string | null;        // the chosen output; null follows the system default
  output: OutputInfo | null;
  error: string | null;         // the last problem (a file that won't play, a lost device) until the next play
};
```

## Developing without a Q2

`cargo run -p fake-q2 -- --card /tmp/fake-card` runs a fake Q2 on port 7474 (discovery on UDP 7475). Pair with
`devices_pair_start("127.0.0.1")`; the code is printed by the fake and served at `GET http://127.0.0.1:7474/_fake/pairing`.
Make things happen "on the player" with `POST /_fake/journal`, for example
`curl -d '{"type":"played","path":"Podcasts/Show/001 Ep.mp3"}' http://127.0.0.1:7474/_fake/journal`. The same card
folder works as a USB card: `devices_sync({target: {via: "usb", root: "/tmp/fake-card"}})`.

For firmware installs the fake reports `--version` (default `V044i`) with the `firmware` feature (`--no-firmware`
plays an older Q2; `--battery 10 --unplugged` a low battery). After `firmware_install` it shows the confirmation until
`curl -d '{"answer":"ok"}' http://127.0.0.1:7474/_fake/firmware` (or `"cancel"`), or answers by itself with
`--firmware-auto ok|cancel`; an OK takes the link away for `--flash-secs` (8), then it answers with the uploaded
tar's version.
