// The desktop player's commands and event (docs/app-api.md, "Player"): the one module that talks to them.
// `lib/nowplaying.svelte.ts` keeps the reactive state the components read.

import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

export type Playable = { kind: "track" | "episode"; id: number };
export type Repeat = "off" | "all" | "one";
export type QueueEntry = {
  item: Playable;
  title: string;
  /** The show for an episode. */
  artist: string;
  album: string | null;
  /** File path (tracks): use convertFileSrc. */
  art: string | null;
  duration: number | null;
  format: string;
};
export type NowPlaying = QueueEntry & { sample_rate: number | null; channels: number | null };
export type QueueView = { entries: QueueEntry[]; index: number | null };
export type OutputDevice = { id: string; name: string; default: boolean };
export type OutputInfo = { device: string; rate: number; channels: number };
export type PlayerState = {
  status: "stopped" | "playing" | "paused";
  index: number | null;
  now: NowPlaying | null;
  position: number;
  duration: number | null;
  volume: number;
  shuffle: boolean;
  repeat: Repeat;
  queue_len: number;
  queue_version: number;
  device: string | null;
  output: OutputInfo | null;
  error: string | null;
};

export const EMPTY: PlayerState = {
  status: "stopped",
  index: null,
  now: null,
  position: 0,
  duration: null,
  volume: 1,
  shuffle: false,
  repeat: "off",
  queue_len: 0,
  queue_version: 0,
  device: null,
  output: null,
  error: null,
};

/** The player's state, or null when this build has no player (the controls then stay disabled). */
export async function probe(): Promise<PlayerState | null> {
  try {
    return await invoke<PlayerState>("player_state");
  } catch {
    return null;
  }
}

export function onState(f: (s: PlayerState) => void): Promise<UnlistenFn> {
  return listen<PlayerState>("player:state", (e) => f(e.payload));
}

/** Every command returns at once; what happens arrives as `player:state`. Rejects with the error text. */
export const commands = {
  playAlbum: (album_id: number, start?: number) => invoke<null>("player_play_album", { album_id, start }),
  playPlaylist: (playlist_id: number, start?: number) => invoke<null>("player_play_playlist", { playlist_id, start }),
  playTracks: (track_ids: number[], start?: number) => invoke<null>("player_play_tracks", { track_ids, start }),
  playEpisode: (episode_id: number) => invoke<null>("player_play_episode", { episode_id }),
  toggle: () => invoke<null>("player_toggle"),
  pause: () => invoke<null>("player_pause"),
  resume: () => invoke<null>("player_resume"),
  stop: () => invoke<null>("player_stop"),
  next: () => invoke<null>("player_next"),
  previous: () => invoke<null>("player_previous"),
  jump: (index: number) => invoke<null>("player_jump", { index }),
  seek: (seconds: number) => invoke<null>("player_seek", { seconds: Math.max(0, seconds) }),
  setVolume: (level: number) => invoke<null>("player_set_volume", { level: Math.min(1, Math.max(0, level)) }),
  setShuffle: (on: boolean) => invoke<null>("player_set_shuffle", { on }),
  setRepeat: (mode: Repeat) => invoke<null>("player_set_repeat", { mode }),
  queue: () => invoke<QueueView>("player_queue"),
  devices: () => invoke<OutputDevice[]>("player_devices"),
  setDevice: (device_id: string | null) => invoke<null>("player_set_device", { device_id }),
};

export const track = (id: number): Playable => ({ kind: "track", id });
export const episode = (id: number): Playable => ({ kind: "episode", id });
