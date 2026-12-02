// One sync of one Q2, followed from its `sync:progress` events: overall progress, per-file states, the queue of what
// is still to go, and how it ended (done, paused, cancelled, the Wi-Fi dropped, failed).

import type * as T from "./types";

export type FileState = "waiting" | "sending" | "sent" | "failed" | "removing" | "removed";
export type Phase =
  | "starting"
  | "journal"
  | "removing"
  | "sending"
  | "committing"
  | "done"
  | "paused"
  | "cancelled"
  | "dropped"
  | "failed";

/** One file of the sync. `seq` is its place in the order the sync works through them (removes, then adds). */
export type QueueFile = {
  path: string;
  seq: number;
  kind: T.PlanKind | null;
  add: boolean;
  title: string;
  group: string;
  size: number;
  done: number;
  state: FileState;
  error?: string;
};

/** Messages from the core that mean the Q2 went away rather than something being wrong. */
const DROPPED = /connection|unreachable|timed? ?out|network|reach|offline|refused|reset/i;

export class SyncRun {
  device_id: string;
  via = $state<"wifi" | "usb">("wifi");
  phase = $state<Phase>("starting");
  running = $state(false);
  pausing = $state(false);
  cancelling = $state(false);
  planned = $state<{ adds: number; removes: number; add_bytes: number; remove_bytes: number } | null>(null);
  overallDone = $state(0);
  overallTotal = $state(0);
  journalEvents = $state(0);
  files = $state<Record<string, QueueFile>>({});
  report = $state<T.SyncReport | null>(null);
  error = $state<string | null>(null);
  startedAt = 0;
  /** For the time estimate: when the first byte went and what was done before it. */
  private rateFrom: { t: number; done: number } | null = null;
  /** Bytes per second, measured. */
  rate = $state<number | null>(null);

  constructor(device_id: string) {
    this.device_id = device_id;
  }

  begin(via: "wifi" | "usb", plan: T.Plan | null) {
    this.via = via;
    this.phase = "starting";
    this.running = true;
    this.pausing = false;
    this.cancelling = false;
    this.report = null;
    this.error = null;
    this.planned = null;
    this.overallDone = 0;
    this.overallTotal = 0;
    this.rate = null;
    this.rateFrom = null;
    this.startedAt = Date.now();
    this.files = {};
    this.load(plan?.adds ?? [], plan?.removes ?? []);
  }

  /** The sync's files from a plan, in the order it works through them. A sync plans again when something changes
   * while it runs: files already through (or failed) stay, waiting ones the new plan dropped go. */
  private load(adds: T.PlanAdd[], removes: T.PlanRemove[]) {
    const old = this.files;
    const files: Record<string, QueueFile> = {};
    let seq = 0;
    for (const r of removes)
      files[r.path] = {
        path: r.path,
        seq: seq++,
        kind: r.kind,
        add: false,
        title: r.title ?? r.path.split("/").pop() ?? r.path,
        group: r.group ?? r.title ?? r.path,
        size: r.size,
        done: 0,
        state: "waiting",
      };
    for (const a of adds)
      files[a.path] = { path: a.path, seq: seq++, kind: a.kind, add: true, title: a.title, group: a.group, size: a.size, done: 0, state: "waiting" };
    for (const f of Object.values(old)) {
      const n = files[f.path];
      if (n) {
        if (f.state !== "waiting") Object.assign(n, { state: f.state, done: f.done, error: f.error });
      } else if (f.state !== "waiting") files[f.path] = { ...f, seq: seq++ };
    }
    this.files = files;
  }

  private file(path: string, add: boolean, title?: string, size = 0): QueueFile {
    let f = this.files[path];
    if (!f) {
      const name = title ?? path.split("/").pop() ?? path;
      const seq = Object.keys(this.files).length;
      this.files[path] = { path, seq, kind: null, add, title: name, group: groupOf(path, title), size, done: 0, state: "waiting" };
      f = this.files[path];
    }
    return f;
  }

  onEvent(e: T.SyncEvent) {
    if (!this.running && e.type !== "done") {
      // An automatic sync the UI didn't start.
      this.begin("wifi", null);
    }
    switch (e.type) {
      case "journal":
        this.phase = "journal";
        this.journalEvents = e.events;
        break;
      case "planned":
        // A second plan of the same sync covers what is left: the bytes already through come on top.
        const through = this.planned ? this.sentBytes() : 0;
        this.overallDone = Math.max(this.overallDone, through);
        this.overallTotal = through + e.add_bytes;
        this.planned = { adds: e.adds, removes: e.removes, add_bytes: e.add_bytes, remove_bytes: e.remove_bytes };
        // The plan the core actually carries out (it can differ from the one shown, and an automatic sync has none).
        if (e.add_files) this.load(e.add_files, e.remove_files ?? []);
        break;
      case "removing": {
        this.phase = "removing";
        for (const f of Object.values(this.files)) if (!f.add && f.state === "removing") f.state = "removed";
        this.file(e.path, false).state = "removing";
        break;
      }
      case "downloading": {
        const f = this.file(e.path, true);
        f.state = "sending";
        break;
      }
      case "uploading": {
        this.phase = "sending";
        this.finishRemoves();
        const f = this.file(e.path, true, e.title, e.size);
        f.state = "sending";
        f.done = e.done;
        f.size = e.size;
        this.overallDone = e.overall_done;
        this.overallTotal = e.overall_total;
        const now = Date.now();
        if (!this.rateFrom) this.rateFrom = { t: now, done: e.overall_done };
        const dt = (now - this.rateFrom.t) / 1000;
        if (dt > 1.5) this.rate = (e.overall_done - this.rateFrom.done) / dt;
        break;
      }
      case "uploaded": {
        const f = this.file(e.path, true);
        f.state = "sent";
        f.done = f.size;
        break;
      }
      case "failed": {
        const f = this.file(e.path, true);
        f.state = "failed";
        f.error = e.error;
        break;
      }
      case "committing":
        this.phase = "committing";
        this.finishRemoves();
        break;
      case "done":
        this.finish(e.report);
        break;
    }
  }

  private sentBytes(): number {
    return Object.values(this.files).reduce((n, f) => n + (f.state === "sent" || f.state === "failed" ? f.size : 0), 0);
  }

  /** Right after a switch while this sync runs, before it plans again (once the file in flight is through): songs
   * switched on join the queue as waiting, songs switched off leave it. The sync's next plan puts in the real list. */
  preview(tracks: T.TrackView[], on: boolean) {
    const key = (title: string, group: string) => `${title}\n${group}`;
    const known = new Map(Object.values(this.files).map((f) => [key(f.title, f.group), f]));
    let seq = Object.values(this.files).reduce((n, f) => Math.max(n, f.seq + 1), 0);
    for (const t of tracks) {
      const title = `${t.artist} – ${t.title}`;
      const group = `${t.album_artist ?? t.artist} – ${t.album}`;
      const f = known.get(key(title, group));
      if (!on) {
        if (f?.add && f.state === "waiting") delete this.files[f.path];
      } else if (!f && t.device === "adding") {
        const path = `track:${t.id}`;
        this.files[path] = { path, seq: seq++, kind: "music", add: true, title, group, size: t.size, done: 0, state: "waiting" };
      }
    }
  }

  private finishRemoves() {
    for (const f of Object.values(this.files)) if (!f.add && f.state === "removing") f.state = "removed";
  }

  finish(report: T.SyncReport) {
    if (!this.running && this.report) return;
    this.running = false;
    this.report = report;
    for (const p of report.removed) if (this.files[p]) this.files[p].state = "removed";
    for (const p of report.added) if (this.files[p]) this.files[p].state = "sent";
    for (const [p, err] of report.failed) {
      const f = this.files[p];
      if (f) {
        f.state = "failed";
        f.error = err;
      }
    }
    const stopped = report.stopped;
    if (!stopped) this.phase = "done";
    else if (this.pausing) this.phase = "paused";
    else if (this.cancelling || /cancel/i.test(stopped)) this.phase = "cancelled";
    else if (DROPPED.test(stopped)) this.phase = "dropped";
    else {
      this.phase = "failed";
      this.error = stopped;
    }
    this.pausing = false;
    this.cancelling = false;
  }

  fail(message: string) {
    if (!this.running) return;
    this.running = false;
    this.error = message;
    this.phase = DROPPED.test(message) ? "dropped" : "failed";
    this.pausing = false;
    this.cancelling = false;
  }

  dismiss() {
    this.phase = "done";
    this.report = null;
    this.error = null;
    this.files = {};
  }

  /** The list is shown while running and after it stopped short; a clean finish shows the summary instead. */
  get showing(): boolean {
    return this.running || this.phase === "paused" || this.phase === "dropped" || this.phase === "failed";
  }

  get fraction(): number {
    if (this.overallTotal > 0) return Math.min(1, this.overallDone / this.overallTotal);
    const all = Object.values(this.files);
    if (!all.length) return 0;
    return all.filter((f) => f.state === "sent" || f.state === "removed").length / all.length;
  }

  /** Seconds left at the measured rate. */
  get eta(): number | null {
    if (!this.rate || this.rate <= 0 || !this.overallTotal) return null;
    return Math.max(0, (this.overallTotal - this.overallDone) / this.rate);
  }

  get counts(): { through: number; total: number } {
    const all = Object.values(this.files);
    return { through: all.filter((f) => f.state === "sent" || f.state === "removed").length, total: all.length };
  }

  /** What is still to go: the file in progress, then the waiting ones in sending order, then what failed. */
  get queue(): QueueFile[] {
    const rank = (f: QueueFile) => (f.state === "sending" || f.state === "removing" ? 0 : f.state === "failed" ? 2 : 1);
    return Object.values(this.files)
      .filter((f) => f.state !== "sent" && f.state !== "removed")
      .sort((a, b) => rank(a) - rank(b) || a.seq - b.seq);
  }

  /** What already went through. */
  get through(): { sent: number; sentBytes: number; removed: number } {
    let sent = 0,
      sentBytes = 0,
      removed = 0;
    for (const f of Object.values(this.files)) {
      if (f.state === "sent") {
        sent++;
        sentBytes += f.size;
      } else if (f.state === "removed") removed++;
    }
    return { sent, sentBytes, removed };
  }
}

/** For files the plan didn't list: the card folder they are in ("Music/Artist/Album/x.flac" → "Artist/Album"). */
function groupOf(path: string, title?: string): string {
  const parts = path.split("/");
  if (parts.length > 2) return parts.slice(1, -1).join(" – ");
  return title ?? path;
}
