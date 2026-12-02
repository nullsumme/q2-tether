// The payloads of the Tauri commands and events, as app/src-tauri/src/commands.rs defines them (snake_case throughout).

export type Channel = "stable" | "dev";

export type Settings = {
  podcast_refresh_hours: number;
  active_device: string | null;
  /** Q2-Tether's own update channel. */
  update_channel: Channel;
  auto_update: boolean;
};

/** The channel and build number this build came from; no channel: a local build. */
export type Build = { version: string; channel: Channel | null; build: number };

export type AppInfo = {
  version: string;
  data_dir: string;
  computer_name: string;
  build: Build;
  /** Why this copy can't update itself (a debug build, not an installed app). */
  update_blocked: string | null;
};

// ---- Q2-Tether's updates (app/src-tauri/src/update.rs)
export type Offer = {
  channel: Channel;
  version: string;
  build: number;
  url: string;
  sha256: string;
  size: number;
  /** A newer build of this build's own channel (downloaded by itself); otherwise it waits for Install. */
  automatic: boolean;
};
export type UpdateState =
  | { phase: "idle" }
  | { phase: "checking" }
  | { phase: "latest" }
  | { phase: "found"; offer: Offer }
  | { phase: "downloading"; offer: Offer; got: number }
  | { phase: "ready"; offer: Offer }
  | { phase: "failed"; why: string };

// ---- Library
export type ItemKind = "album" | "playlist" | "track";
export type Item = { kind: ItemKind; id: number };
export type OnDevice = "off" | "partial" | "on";
export type DeviceState = "on" | "adding" | "removing" | "off";

export type Folder = { id: number; path: string; tracks: number };
export type ScanProgress = { folder: string; done: number; total: number };
export type ScanReport = {
  added: number;
  updated: number;
  removed: number;
  unchanged: number;
  errors: [string, string][];
};

export type AlbumView = {
  id: number;
  title: string;
  artist_id: number;
  artist: string;
  year: number | null;
  art: string | null;
  tracks: number;
  duration_ms: number;
  size: number;
  on_device: OnDevice;
  on_q2: number;
};
export type Artist = { id: number; name: string; albums: number; tracks: number };
export type TrackView = {
  id: number;
  path: string;
  album_id: number;
  artist_id: number;
  title: string;
  artist: string;
  album_artist: string | null;
  album: string;
  track_no: number | null;
  disc_no: number | null;
  disc_total: number | null;
  year: number | null;
  genre: string | null;
  duration_ms: number | null;
  format: string;
  sample_rate: number | null;
  bit_depth: number | null;
  channels: number | null;
  size: number;
  art: string | null;
  play_count: number;
  favourite: boolean;
  last_played: number | null;
  wanted: boolean;
  device: DeviceState;
};
export type AlbumDetail = { album: AlbumView; tracks: TrackView[] };
export type Playlist = { id: number; name: string; source: string | null; tracks: number; on_device: boolean };
export type TrackFilter = {
  album_id?: number;
  artist_id?: number;
  playlist_id?: number;
  search?: string;
  limit?: number;
};
export type M3uImport = { playlist_id: number; missing: string[] };

// ---- Podcasts
export type Rules = {
  device: "latest_unplayed" | "latest" | "all_downloaded" | "none";
  device_n: number;
  played: "remove" | "keep";
  local: "download_new" | "stream_only" | "delete_after_days";
  local_days: number;
};
export type Show = {
  id: number;
  feed_url: string;
  title: string;
  author: string | null;
  description: string | null;
  image_url: string | null;
  link: string | null;
  last_checked: number | null;
  rules: Rules;
  episodes: number;
  unplayed: number;
  downloaded: number;
};
export type EpisodeView = {
  id: number;
  show_id: number;
  guid: string;
  title: string;
  description: string | null;
  published: number | null;
  number: number | null;
  url: string;
  mime: string | null;
  duration_s: number | null;
  local_path: string | null;
  size: number | null;
  sha256: string | null;
  played: boolean;
  position: number | null;
  pinned: number;
  device: DeviceState;
};
export type PodcastRefresh = {
  new_episodes: number;
  failed: [number, string][];
  housekeeping: { downloaded: number[]; deleted: number[]; failed: [number, string][] };
};

// ---- Devices
export type Status = {
  battery: number | null;
  charging: boolean;
  card: { present: boolean; total: number; free: number; managed: number };
  playing: boolean;
  link: { via: string; idle_off_in: number | null };
  manifest_generation: number;
  journal_last: number;
};
export type DeviceView = {
  device_id: string;
  name: string;
  host: string;
  paired_at: number;
  online: boolean;
  status: Status | null;
  seen_at: number | null;
  synced_at: number | null;
  active: boolean;
  syncing: boolean;
};
export type Found = { device_id: string; name: string; host: string; tether: number };
export type Hello = {
  tether: number;
  device_id: string;
  name: string;
  model: string;
  firmware: string;
  /** The installed firmware's updater identity ("V044i"); missing on an older Q2. */
  version?: string | null;
  /** Optional calls: "firmware" when it installs firmware from here. */
  features?: string[];
  paired: boolean;
};
export type PairingStarted = {
  host: string;
  device_id: string;
  name: string;
  expires_in: number;
  client_name: string;
};
export type UsbCard = { root: string; device_id: string };
export type LogEntry = {
  id: number;
  seq: number;
  at: number;
  event: "played" | "position" | "favourite" | "remove_request" | "keep_request" | "plays";
  path: string;
  detail: string | null;
  title: string | null;
};
export type DeviceSeen = { device_id: string; online: boolean; status: Status | null };

// ---- Sync
export type TargetRef = { via: "wifi"; device_id: string } | { via: "usb"; root: string };
export type PlanOptions = { remove_untracked?: boolean };
export type SyncOptions = { apply_removes?: boolean; plan?: PlanOptions };
export type Source = { kind: "track" | "episode" | "playlist"; id: number };
export type PlanKind = "music" | "podcast" | "playlist";
export type PlanAdd = {
  path: string;
  kind: PlanKind;
  size: number;
  source: Source;
  title: string;
  group: string;
  reason: string;
  replaces: boolean;
  needs_download: boolean;
};
export type PlanRemove = {
  path: string;
  kind: PlanKind;
  size: number;
  title: string | null;
  group: string | null;
  reason: string;
};
export type Plan = {
  device_id: string;
  generation: number;
  adds: PlanAdd[];
  removes: PlanRemove[];
  keep: number;
  keep_bytes: number;
  add_bytes: number;
  remove_bytes: number;
  free: number | null;
  fits: boolean;
  untracked: string[];
};
export type SyncReport = {
  via: "wifi" | "usb";
  journal_events: number;
  added: string[];
  removed: string[];
  failed: [string, string][];
  bytes: number;
  removes_held: number;
  stopped: string | null;
  library_pending: boolean;
};
export type SyncEvent =
  | { type: "journal"; events: number }
  | {
      type: "planned";
      adds: number;
      removes: number;
      add_bytes: number;
      remove_bytes: number;
      /** The files that go over, in sending order. */
      add_files: PlanAdd[];
      /** The files removed first; empty when removes are held. */
      remove_files: PlanRemove[];
    }
  | { type: "removing"; index: number; total: number; path: string }
  | { type: "downloading"; path: string; done: number; total: number | null }
  | {
      type: "uploading";
      index: number;
      total: number;
      path: string;
      title: string;
      done: number;
      size: number;
      overall_done: number;
      overall_total: number;
    }
  | { type: "uploaded"; path: string }
  | { type: "failed"; path: string; error: string }
  | { type: "committing" }
  | { type: "done"; report: SyncReport };
export type SyncProgress = { device_id: string; event: SyncEvent };

// ---- Firmware
export type Flavor = "tether" | "stock" | "other";
export type FirmwareFile = { path: string; size: number; sha256: string; version: string; flavor: Flavor };
export type Outcome = "updated" | "declined" | "not_updated" | "no_link";
export type InstallReport = { outcome: Outcome; version: string | null; hello: Hello | null };
export type FirmwareEvent =
  | { type: "checked"; version: string; size: number; flavor: Flavor; installed: string | null }
  | { type: "uploading"; done: number; size: number }
  | { type: "confirm" }
  | { type: "installing" }
  | { type: "copying"; done: number; size: number }
  | { type: "done"; report: InstallReport };
export type FirmwareProgress = { device_id: string; event: FirmwareEvent };
