// The desktop player, as the UI sees it: the one module that talks to the player's Tauri commands. The Rust side
// (core/src/player.rs and its commands) is being built separately; `lib/nowplaying.svelte.ts` keeps the reactive
// state the components read.
//
// TODO(player): check these against the real commands once they land. Assumed shape (mirrors core/src/player.rs):
//   player_state                      -> PlayerState
//   player_play     {queue, start}    queue: Playable[], replaces the queue and starts at `start`
//   player_pause, player_resume, player_next, player_previous, player_stop
//   player_seek     {seconds}
//   player_volume   {level}           0.0 – 1.0
//   event "player:state"              PlayerState, on every change and while playing
// Until `player_state` answers, `probe()` resolves to null and the UI shows the controls disabled.

import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

/** What can be played (serde: tag "kind", content "id"). */
export type Playable = { kind: "track"; id: number } | { kind: "episode"; id: number };

export type PlayerState = {
  queue: Playable[];
  index: number | null;
  playing: boolean;
  /** Seconds into the current item. */
  position: number;
  /** 0.0 – 1.0. */
  volume: number;
  /** Seconds, when the player knows the current item's length. */
  duration?: number | null;
};

export const EMPTY: PlayerState = { queue: [], index: null, playing: false, position: 0, volume: 1 };

/** The disabled controls' tooltip while the player isn't there. */
export const NOT_READY = "The desktop player isn't built yet";

export const track = (id: number): Playable => ({ kind: "track", id });
export const episode = (id: number): Playable => ({ kind: "episode", id });

/** The player's state, or null when this build has no player commands. */
export async function probe(): Promise<PlayerState | null> {
  try {
    return { ...EMPTY, ...(await invoke<PlayerState>("player_state")) };
  } catch {
    return null; // "command player_state not found"
  }
}

export function onState(f: (s: PlayerState) => void): Promise<UnlistenFn> {
  return listen<PlayerState>("player:state", (e) => f({ ...EMPTY, ...e.payload }));
}

/** Each call answers the new state when the command returns one, else null. Rejects with the error text. */
async function call(cmd: string, args?: Record<string, unknown>): Promise<PlayerState | null> {
  const s = await invoke<unknown>(cmd, args);
  return s && typeof s === "object" && "queue" in s ? { ...EMPTY, ...(s as PlayerState) } : null;
}

export const commands = {
  play: (queue: Playable[], start = 0) => call("player_play", { queue, start }),
  pause: () => call("player_pause"),
  resume: () => call("player_resume"),
  next: () => call("player_next"),
  previous: () => call("player_previous"),
  seek: (seconds: number) => call("player_seek", { seconds: Math.max(0, seconds) }),
  volume: (level: number) => call("player_volume", { level: Math.min(1, Math.max(0, level)) }),
  stop: () => call("player_stop"),
};
