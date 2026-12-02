// Typed wrappers around the Tauri commands in app/src-tauri/src/commands.rs. A failing command rejects with a string.

import { invoke, convertFileSrc } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import type * as T from "./types";

/** An image URL for a local file path (album art), or null. */
export function artUrl(path: string | null | undefined): string | null {
  return path ? convertFileSrc(path) : null;
}

/** The message of a rejected command or a thrown error. */
export function errorText(e: unknown): string {
  if (typeof e === "string") return e;
  if (e instanceof Error) return e.message;
  return String(e);
}

export const api = {
  appInfo: () => invoke<T.AppInfo>("app_info"),
  settingsGet: () => invoke<T.Settings>("settings_get"),
  settingsSet: (settings: T.Settings) => invoke<null>("settings_set", { settings }),

  // Q2-Tether's own updates
  updateState: () => invoke<T.UpdateState>("update_state"),
  updateCheck: (channel: T.Channel) => invoke<T.UpdateState>("update_check", { channel }),
  updateInstall: () => invoke<T.UpdateState>("update_install"),
  updateRestart: () => invoke<null>("update_restart"),

  // Library
  folders: () => invoke<T.Folder[]>("library_folders"),
  addFolder: (path: string) => invoke<T.Folder>("library_add_folder", { path }),
  removeFolder: (id: number) => invoke<null>("library_remove_folder", { id }),
  scan: (folder_id?: number) => invoke<T.ScanReport>("library_scan", { folder_id }),
  albums: () => invoke<T.AlbumView[]>("library_albums"),
  album: (id: number) => invoke<T.AlbumDetail>("library_album", { id }),
  artists: () => invoke<T.Artist[]>("library_artists"),
  artistAlbums: (artist_id: number) => invoke<T.AlbumView[]>("library_artist_albums", { artist_id }),
  tracks: (filter?: T.TrackFilter) => invoke<T.TrackView[]>("library_tracks", { filter }),
  playlists: () => invoke<T.Playlist[]>("library_playlists"),
  playlistCreate: (name: string, track_ids: number[]) =>
    invoke<number>("library_playlist_create", { name, track_ids }),
  playlistSetTracks: (id: number, track_ids: number[]) =>
    invoke<null>("library_playlist_set_tracks", { id, track_ids }),
  playlistRename: (id: number, name: string) => invoke<null>("library_playlist_rename", { id, name }),
  playlistDelete: (id: number) => invoke<null>("library_playlist_delete", { id }),
  importM3u: (path: string) => invoke<T.M3uImport>("library_import_m3u", { path }),
  setOnDevice: (item: T.Item, on: boolean) => invoke<null>("library_set_on_device", { item, on }),

  // Podcasts
  shows: () => invoke<T.Show[]>("podcasts_shows"),
  subscribe: (url: string, rules?: T.Rules) => invoke<T.Show>("podcasts_subscribe", { url, rules }),
  unsubscribe: (show_id: number) => invoke<null>("podcasts_unsubscribe", { show_id }),
  episodes: (show_id: number) => invoke<T.EpisodeView[]>("podcasts_episodes", { show_id }),
  setRules: (show_id: number, rules: T.Rules) => invoke<null>("podcasts_set_rules", { show_id, rules }),
  refreshPodcasts: () => invoke<T.PodcastRefresh>("podcasts_refresh"),
  setPlayed: (episode_id: number, played: boolean) =>
    invoke<null>("podcasts_set_played", { episode_id, played }),

  // Devices and sync
  devices: () => invoke<T.DeviceView[]>("devices_list"),
  discover: (timeout_ms?: number) => invoke<T.Found[]>("devices_discover", { timeout_ms }),
  hello: (host: string) => invoke<T.Hello>("devices_hello", { host }),
  pairStart: (host: string) => invoke<T.PairingStarted>("devices_pair_start", { host }),
  pairFinish: (code: string) => invoke<T.DeviceView>("devices_pair_finish", { code }),
  deviceStatus: (device_id: string) => invoke<T.DeviceView>("devices_status", { device_id }),
  setActive: (device_id: string) => invoke<null>("devices_set_active", { device_id }),
  forget: (device_id: string) => invoke<null>("devices_forget", { device_id }),
  rename: (device_id: string, name: string) => invoke<T.DeviceView>("devices_rename", { device_id, name }),
  journal: (device_id: string, limit?: number) => invoke<T.LogEntry[]>("devices_journal", { device_id, limit }),
  usbCards: () => invoke<T.UsbCard[]>("devices_usb_cards"),
  plan: (target: T.TargetRef, options?: T.PlanOptions) => invoke<T.Plan>("devices_plan", { target, options }),
  sync: (target: T.TargetRef, options?: T.SyncOptions) => invoke<T.SyncReport>("devices_sync", { target, options }),
  syncCancel: (device_id: string) => invoke<boolean>("devices_sync_cancel", { device_id }),

  // Firmware
  firmwareCheck: (path: string) => invoke<T.FirmwareFile>("firmware_check", { path }),
  firmwareInstall: (device_id: string, path: string) =>
    invoke<T.InstallReport>("firmware_install", { device_id, path }),
  firmwareInstallCancel: (device_id: string) => invoke<boolean>("firmware_install_cancel", { device_id }),
  firmwareCopyToCard: (root: string, path: string) => invoke<T.FirmwareFile>("firmware_copy_to_card", { root, path }),

  // Native pickers (app/src-tauri/src/dialogs.rs)
  pickFolder: (title: string) => invoke<string | null>("dialog_open", { directory: true, title }),
  pickFile: (title: string, filters: { name: string; extensions: string[] }[]) =>
    invoke<string | null>("dialog_open", { directory: false, title, filters }),
};

export const events = {
  scan: (f: (p: T.ScanProgress) => void): Promise<UnlistenFn> => listen<T.ScanProgress>("library:scan", (e) => f(e.payload)),
  /** A background rescan (at launch, or a folder's files changed) added, updated or removed tracks. */
  libraryChanged: (f: (r: T.ScanReport) => void): Promise<UnlistenFn> =>
    listen<T.ScanReport>("library:changed", (e) => f(e.payload)),
  sync: (f: (p: T.SyncProgress) => void): Promise<UnlistenFn> => listen<T.SyncProgress>("sync:progress", (e) => f(e.payload)),
  deviceStatus: (f: (p: T.DeviceSeen) => void): Promise<UnlistenFn> =>
    listen<T.DeviceSeen>("devices:status", (e) => f(e.payload)),
  deviceJournal: (f: (p: { device_id: string }) => void): Promise<UnlistenFn> =>
    listen<{ device_id: string }>("devices:journal", (e) => f(e.payload)),
  firmware: (f: (p: T.FirmwareProgress) => void): Promise<UnlistenFn> =>
    listen<T.FirmwareProgress>("firmware:progress", (e) => f(e.payload)),
  update: (f: (s: T.UpdateState) => void): Promise<UnlistenFn> => listen<T.UpdateState>("update:state", (e) => f(e.payload)),
};
