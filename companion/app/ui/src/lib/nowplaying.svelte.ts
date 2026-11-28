// The player's state for the components, over the adapter in player.ts, plus what the queue's items are (titles,
// art) from the library and podcast lists the UI already has.

import { api } from "./api";
import { app } from "./app.svelte";
import { EMPTY, NOT_READY, commands, onState, probe, track, episode, type Playable, type PlayerState } from "./player";
import type { EpisodeView, TrackView } from "./types";

export type NowItem = {
  key: string;
  playable: Playable;
  title: string;
  /** "Artist · Album" or the show. */
  sub: string;
  art: string | null;
  duration: number | null;
  format: string | null;
  track?: TrackView;
  episode?: EpisodeView;
};

class NowPlaying {
  available = $state(false);
  state = $state<PlayerState>({ ...EMPTY });
  error = $state<string | null>(null);
  readonly notReady = NOT_READY;
  private tracks = $state<Record<number, TrackView>>({});
  /** What the queue was started from ("Bright Lanterns"), for "Up next from …". */
  source = $state<string | null>(null);

  current = $derived<Playable | null>(this.state.index != null ? (this.state.queue[this.state.index] ?? null) : null);
  item = $derived<NowItem | null>(this.current ? this.describe(this.current) : null);
  upNext = $derived<NowItem[]>(
    this.state.index == null ? [] : this.state.queue.slice(this.state.index + 1).map((p) => this.describe(p)),
  );

  async init() {
    const s = await probe();
    if (!s) return;
    this.available = true;
    this.state = s;
    await onState((st) => (this.state = st));
    await this.fillUnknown();
  }

  remember(ts: TrackView[]) {
    const next = { ...this.tracks };
    for (const t of ts) next[t.id] = t;
    this.tracks = next;
  }

  /** Looks up tracks the queue has that this window hasn't seen (after a restart). */
  private async fillUnknown() {
    if (this.state.queue.some((p) => p.kind === "track" && !this.tracks[p.id])) {
      this.remember(await api.tracks().catch(() => []));
    }
  }

  describe(p: Playable): NowItem {
    if (p.kind === "track") {
      const t = this.tracks[p.id];
      return {
        key: `t${p.id}`,
        playable: p,
        title: t?.title ?? "Unknown song",
        sub: t ? `${t.artist} · ${t.album}` : "",
        art: t?.art ?? null,
        duration: t?.duration_ms != null ? t.duration_ms / 1000 : null,
        format: t?.format ?? null,
        track: t,
      };
    }
    let e: EpisodeView | undefined;
    for (const list of Object.values(app.episodes)) {
      e = list.find((x) => x.id === p.id);
      if (e) break;
    }
    const show = e ? app.shows.find((s) => s.id === e!.show_id) : undefined;
    return {
      key: `e${p.id}`,
      playable: p,
      title: e ? (e.number != null ? `#${e.number} · ${e.title}` : e.title) : "Unknown episode",
      sub: show?.title ?? "",
      art: null,
      duration: e?.duration_s ?? null,
      format: null,
      episode: e,
    };
  }

  private async call(f: () => Promise<PlayerState | null>) {
    if (!this.available) return;
    try {
      this.error = null;
      const s = await f();
      if (s) this.state = s;
    } catch (e) {
      this.error = String(e);
      app.say(String(e), true);
    }
  }

  playTracks(ts: TrackView[], start = 0, source: string | null = null) {
    if (!ts.length) return;
    this.remember(ts);
    this.source = source;
    return this.call(() => commands.play(ts.map((t) => track(t.id)), start));
  }

  shuffleTracks(ts: TrackView[], source: string | null = null) {
    const a = [...ts];
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    return this.playTracks(a, 0, source);
  }

  playEpisode(e: EpisodeView, source: string | null = null) {
    this.source = source;
    return this.call(() => commands.play([episode(e.id)], 0));
  }

  /** Jumps to an item later in the queue. */
  playAt(index: number) {
    return this.call(() => commands.play(this.state.queue, index));
  }

  toggle() {
    if (this.state.playing) return this.call(commands.pause);
    if (this.current) return this.call(commands.resume);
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
    return this.call(() => commands.volume(v));
  }
  clear() {
    return this.call(commands.stop);
  }

  isCurrent(p: Playable): boolean {
    const c = this.current;
    return !!c && c.kind === p.kind && c.id === p.id;
  }
}

export const now = new NowPlaying();
