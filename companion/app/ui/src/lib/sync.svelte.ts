// One sync of one Q2, followed from its `sync:progress` events: overall progress, per-file states, the rows of the
// "This sync" list, and how it ended (done, paused, cancelled, the Wi-Fi dropped, failed).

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

type FileRow = { path: string; kind: T.PlanKind | null; add: boolean; title: string; group: string; size: number; done: number; state: FileState; error?: string };

export type SyncRow = {
  key: string;
  add: boolean;
  kind: T.PlanKind | null;
  title: string;
  files: number;
  size: number;
  done: number;
  /** Of the group's files: how many are through. */
  through: number;
  state: "waiting" | "sending" | "removing" | "sent" | "removed" | "failed";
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
  files = $state<Record<string, FileRow>>({});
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
    const files: Record<string, FileRow> = {};
    for (const a of plan?.adds ?? [])
      files[a.path] = { path: a.path, kind: a.kind, add: true, title: a.title, group: a.group, size: a.size, done: 0, state: "waiting" };
    for (const r of plan?.removes ?? [])
      files[r.path] = {
        path: r.path,
        kind: r.kind,
        add: false,
        title: r.title ?? r.path,
        group: r.group ?? r.title ?? r.path,
        size: r.size,
        done: 0,
        state: "waiting",
      };
    this.files = files;
  }

  private file(path: string, add: boolean, title?: string, size = 0): FileRow {
    let f = this.files[path];
    if (!f) {
      const name = title ?? path.split("/").pop() ?? path;
      this.files[path] = { path, kind: null, add, title: name, group: groupOf(path, title), size, done: 0, state: "waiting" };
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
        this.planned = { adds: e.adds, removes: e.removes, add_bytes: e.add_bytes, remove_bytes: e.remove_bytes };
        this.overallTotal = e.add_bytes;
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

  /** Files grouped as the plan groups them (an album, a show, the playlists), adds first in plan order. */
  get rows(): SyncRow[] {
    const groups = new Map<string, FileRow[]>();
    for (const f of Object.values(this.files)) {
      const k = (f.add ? "+" : "−") + f.group;
      const g = groups.get(k);
      if (g) g.push(f);
      else groups.set(k, [f]);
    }
    const rows: SyncRow[] = [];
    for (const [key, fs] of groups) {
      const add = fs[0].add;
      const size = fs.reduce((n, f) => n + f.size, 0);
      const done = fs.reduce((n, f) => n + (f.state === "sent" || f.state === "removed" ? f.size : f.done), 0);
      const through = fs.filter((f) => f.state === "sent" || f.state === "removed").length;
      const failed = fs.find((f) => f.state === "failed");
      let state: SyncRow["state"] = "waiting";
      if (failed) state = "failed";
      else if (through === fs.length) state = add ? "sent" : "removed";
      else if (fs.some((f) => f.state === "sending" || (f.state === "sent" && through < fs.length))) state = "sending";
      else if (fs.some((f) => f.state === "removing" || f.state === "removed")) state = "removing";
      rows.push({
        key,
        add,
        kind: fs[0].kind,
        title: fs.length === 1 ? fs[0].title : fs[0].group,
        files: fs.length,
        size,
        done,
        through,
        state,
        error: failed?.error,
      });
    }
    // As the mock: what went through on top, then what is going, then what waits; adds before removes.
    const order = { sent: 0, removed: 0, sending: 1, removing: 1, failed: 2, waiting: 3 };
    return rows.sort((a, b) => order[a.state] - order[b.state] || Number(b.add) - Number(a.add));
  }
}

/** For files the plan didn't list: the card folder they are in ("Music/Artist/Album/x.flac" → "Artist/Album"). */
function groupOf(path: string, title?: string): string {
  const parts = path.split("/");
  if (parts.length > 2) return parts.slice(1, -1).join(" – ");
  return title ?? path;
}
