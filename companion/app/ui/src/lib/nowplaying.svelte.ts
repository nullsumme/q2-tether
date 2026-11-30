// The player's state for the components, over the commands in player.ts: the `player:state` events, the queue
// (refetched when `queue_version` changes), and the library rows of the songs in it (for links and Q2 states).

import { api, errorText } from "./api";
import { app } from "./app.svelte";
import { EMPTY, commands, onState, probe, type OutputDevice, type Playable, type PlayerState, type QueueEntry, type QueueView, type Repeat } from "./player";
import type { EpisodeView, TrackView } from "./types";

class NowPlaying {
  available = $state(false);
  state = $state<PlayerState>({ ...EMPTY });
  queue = $state<QueueView>({ entries: [], index: null });
  outputs = $state<OutputDevice[]>([]);
  readonly notReady = "The desktop player isn't available in this build";
  /** Library rows by track id, for what the queue entries don't carry (album and artist ids, the Q2 state). */
  private tracks = $state<Record<number, TrackView>>({});
  /** What the queue was started from ("Bright Lanterns"), for "Up next from …". */
  source = $state<string | null>(null);
  private queueVersion = -1;

  item = $derived<QueueEntry | null>(this.state.now);
  playing = $derived(this.state.status === "playing");
  track = $derived<TrackView | null>(this.state.now?.item.kind === "track" ? (this.tracks[this.state.now.item.id] ?? null) : null);
  upNext = $derived<QueueEntry[]>(this.queue.index == null ? this.queue.entries : this.queue.entries.slice(this.queue.index + 1));

  async init() {
    const s = await probe();
    if (!s) return;
    this.available = true;
    this.apply(s);
    await onState((st) => this.apply(st));
    this.outputs = await commands.devices().catch(() => []);
  }

  private apply(s: PlayerState) {
    const errorBefore = this.state.error;
    this.state = s;
    if (s.queue_version !== this.queueVersion) {
      this.queueVersion = s.queue_version;
      void this.loadQueue();
    } else if (this.queue.index !== s.index) {
      this.queue = { ...this.queue, index: s.index };
    }
    if (s.error && s.error !== errorBefore) app.say(s.error, true);
    const it = s.now?.item;
    if (it?.kind === "track" && !this.tracks[it.id]) void this.fillUnknown();
  }

  private async loadQueue() {
    try {
      this.queue = await commands.queue();
    } catch {
      /* keeps the last one */
    }
  }

  remember(ts: TrackView[]) {
    const next = { ...this.tracks };
    for (const t of ts) next[t.id] = t;
    this.tracks = next;
  }

  trackOf(p: Playable): TrackView | null {
    return p.kind === "track" ? (this.tracks[p.id] ?? null) : null;
  }

  private filling = false;
  private async fillUnknown() {
    if (this.filling) return;
    this.filling = true;
    this.remember(await api.tracks().catch(() => []));
    this.filling = false;
  }

  private async call(f: () => Promise<unknown>) {
    if (!this.available) return;
    try {
      await f();
    } catch (e) {
      app.say(errorText(e), true);
    }
  }

  /** Plays songs in the given order from `start` (Play turns shuffle off, as Shuffle turns it on). */
  playTracks(ts: TrackView[], start = 0, source: string | null = null) {
    if (!ts.length) return;
    this.remember(ts);
    this.source = source;
    return this.call(async () => {
      if (this.state.shuffle) await commands.setShuffle(false);
      await commands.playTracks(
        ts.map((t) => t.id),
        start,
      );
    });
  }

  shuffleTracks(ts: TrackView[], source: string | null = null) {
    if (!ts.length) return;
    this.remember(ts);
    this.source = source;
    return this.call(async () => {
      if (!this.state.shuffle) await commands.setShuffle(true);
      await commands.playTracks(ts.map((t) => t.id));
    });
  }

  playEpisode(e: EpisodeView, source: string | null = null) {
    this.source = source;
    return this.call(() => commands.playEpisode(e.id));
  }

  /** Plays the entry `offset` places after the current one in the queue. */
  jump(index: number) {
    return this.call(() => commands.jump(index));
  }
  toggle() {
    return this.call(commands.toggle);
  }
  next() {
    return this.call(commands.next);
  }
  previous() {
    return this.call(commands.previous);
  }
  seek(s: number) {
    return this.call(() => commands.seek(s));
  }
  skip(by: number) {
    return this.seek(this.state.position + by);
  }
  volume(v: number) {
    return this.call(() => commands.setVolume(v));
  }
  setShuffle(on: boolean) {
    return this.call(() => commands.setShuffle(on));
  }
  cycleRepeat() {
    const next: Record<Repeat, Repeat> = { off: "all", all: "one", one: "off" };
    return this.call(() => commands.setRepeat(next[this.state.repeat]));
  }
  setOutput(id: string | null) {
    return this.call(() => commands.setDevice(id));
  }
  async refreshOutputs() {
    if (this.available) this.outputs = await commands.devices().catch(() => this.outputs);
  }
  clear() {
    return this.call(commands.stop);
  }

  isCurrent(p: Playable): boolean {
    const c = this.state.now?.item;
    return !!c && c.kind === p.kind && c.id === p.id;
  }
}

export const now = new NowPlaying();
