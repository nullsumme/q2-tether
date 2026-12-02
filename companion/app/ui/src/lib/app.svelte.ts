// The app's shared state: library, podcasts, devices and the next sync's plan, loaded from the commands and kept
// fresh from the events. Pages read it; they load their own details (an album's tracks, a show's episodes).

import { api, events, errorText } from "./api";
import { nav } from "./nav.svelte";
import type * as T from "./types";
import { SyncRun } from "./sync.svelte";
import { FirmwareRun } from "./firmware.svelte";

const NEW_DAYS = 7;

/** An episode counts as NEW while unplayed, not started and published in the last week. */
export function isNew(e: T.EpisodeView, now = Date.now() / 1000): boolean {
  return !e.played && !e.position && e.published != null && now - e.published < NEW_DAYS * 86400;
}

export type ScanState = {
  /** Folder ids still to scan, the first is being read. */
  queue: number[];
  folder: string;
  done: number;
  total: number;
  report: T.ScanReport | null;
};

class AppStore {
  ready = $state(false);
  fatal = $state<string | null>(null);
  info = $state<T.AppInfo | null>(null);
  settings = $state<T.Settings>({
    podcast_refresh_hours: 6,
    active_device: null,
    update_channel: "stable",
    auto_update: true,
  });
  /** Q2-Tether's own update (the settings sheet, the restart toast). */
  update = $state<T.UpdateState>({ phase: "idle" });

  folders = $state<T.Folder[]>([]);
  albums = $state<T.AlbumView[]>([]);
  artists = $state<T.Artist[]>([]);
  playlists = $state<T.Playlist[]>([]);
  shows = $state<T.Show[]>([]);
  /** Episodes by show, for the NEW counts and the "on Pocket" lines. */
  episodes = $state<Record<number, T.EpisodeView[]>>({});
  scan = $state<ScanState | null>(null);

  devices = $state<T.DeviceView[]>([]);
  /** hello answers by device id (model, firmware), when reachable. */
  hellos = $state<Record<string, T.Hello>>({});
  plan = $state<T.Plan | null>(null);
  planError = $state<string | null>(null);
  planLoading = $state(false);
  usbCards = $state<T.UsbCard[]>([]);
  /** The current or last sync per device. */
  syncs = $state<Record<string, SyncRun>>({});
  /** Bumped when a Q2's journal was taken into the library: the device page reloads what came from it. */
  journalTicks = $state<Record<string, number>>({});
  /** The current or last firmware install (or card copy) per device. */
  firmware = $state<Record<string, FirmwareRun>>({});

  /** A message for the bottom-of-window toast, with a button when it offers something. */
  toast = $state<{ text: string; error: boolean; action?: { label: string; run: () => void } } | null>(null);
  query = $state("");
  /** The open confirmation dialog, answered through `resolve`. */
  asking = $state<{ title: string; text: string; ok: string; danger: boolean; resolve: (yes: boolean) => void } | null>(null);

  active = $derived<T.DeviceView | null>(this.devices.find((d) => d.active) ?? this.devices[0] ?? null);
  /** The active Q2's name for labels ("On Pocket"), "Q2" when none is paired. */
  deviceName = $derived(this.devices.find((d) => d.active)?.name ?? this.devices[0]?.name ?? "Q2");
  activeSync = $derived<SyncRun | null>(this.active ? (this.syncs[this.active.device_id] ?? null) : null);
  newEpisodes = $derived(
    Object.values(this.episodes).reduce((n, eps) => n + eps.filter((e) => isNew(e)).length, 0),
  );
  /** Bytes of podcast episodes on the active Q2 (the storage bar's purple). */
  podcastBytes = $derived(
    Object.values(this.episodes).reduce(
      (n, eps) => n + eps.filter((e) => e.device === "on" || e.device === "removing").reduce((m, e) => m + (e.size ?? 0), 0),
      0,
    ),
  );
  albumsOnPocket = $derived(this.albums.filter((a) => a.on_device !== "off").length);

  private planTimer: ReturnType<typeof setTimeout> | undefined;
  private toastTimer: ReturnType<typeof setTimeout> | undefined;

  async init() {
    try {
      await Promise.all([
        events.scan((p) => this.onScan(p)),
        events.libraryChanged(() => void this.libraryChanged()),
        events.sync((p) => {
          const run = this.syncFor(p.device_id);
          const started = run.running;
          run.onEvent(p.event);
          // An automatic sync the UI didn't start: what it changed shows once it is over.
          if (p.event.type === "done" && !started) void this.afterSync();
        }),
        events.deviceStatus((p) => this.onDeviceSeen(p)),
        events.deviceJournal((p) => this.journalTaken(p.device_id)),
        events.firmware((p) => this.firmwareFor(p.device_id).onEvent(p.event)),
        events.update((u) => this.onUpdate(u)),
      ]);
      const [info, settings, folders, update] = await Promise.all([
        api.appInfo(),
        api.settingsGet(),
        api.folders(),
        api.updateState(),
      ]);
      this.info = info;
      this.settings = settings;
      this.update = update;
      this.folders = folders;
      if (!folders.length) nav.replace({ name: "welcome" });
      await Promise.all([this.loadLibrary(), this.loadPodcasts(), this.loadDevices()]);
      this.ready = true;
      void this.lookForDevices();
      setInterval(() => void this.pollUsb(), 3000);
    } catch (e) {
      this.fatal = errorText(e);
    }
  }

  say(text: string, error = false) {
    this.toast = { text, error };
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => (this.toast = null), error ? 8000 : 4000);
  }

  private onUpdate(u: T.UpdateState) {
    const was = this.update.phase;
    this.update = u;
    // A build that downloaded by itself: offered once, until dismissed (it goes in at the quit anyway).
    if (u.phase === "ready" && was !== "ready" && !nav.settings) {
      clearTimeout(this.toastTimer);
      this.toast = {
        text: `Q2-Tether ${u.offer.version} is ready. It installs when you quit, or now:`,
        error: false,
        action: { label: "Restart to Update", run: () => void this.restartToUpdate() },
      };
    }
  }

  async checkForUpdates(channel = this.settings.update_channel) {
    this.update = { phase: "checking" };
    this.update = await api.updateCheck(channel).catch((e) => ({ phase: "failed" as const, why: errorText(e) }));
  }

  async installUpdate() {
    this.update = await api.updateInstall().catch((e) => ({ phase: "failed" as const, why: errorText(e) }));
  }

  async restartToUpdate() {
    this.toast = null;
    await this.run(api.updateRestart(), "Couldn't install the update");
  }

  /** Asks in a dialog; answers whether the user said yes. */
  confirm(title: string, text: string, ok: string, danger = true): Promise<boolean> {
    this.asking?.resolve(false);
    return new Promise((resolve) => {
      this.asking = {
        title,
        text,
        ok,
        danger,
        resolve: (yes) => {
          this.asking = null;
          resolve(yes);
        },
      };
    });
  }

  /** Runs a command; shows its error as a toast and answers undefined when it fails. */
  async run<R>(p: Promise<R>, what?: string): Promise<R | undefined> {
    try {
      return await p;
    } catch (e) {
      this.say((what ? what + ": " : "") + errorText(e), true);
      return undefined;
    }
  }

  // ---- Library

  async loadLibrary() {
    const [albums, artists, playlists, folders] = await Promise.all([
      api.albums(),
      api.artists(),
      api.playlists(),
      api.folders(),
    ]);
    this.albums = albums;
    this.artists = artists;
    this.playlists = playlists;
    this.folders = folders;
  }

  async addFolder() {
    const path = await this.run(api.pickFolder("Add a music folder"));
    if (!path) return;
    const f = await this.run(api.addFolder(path), "Couldn't add the folder");
    if (!f) return;
    this.folders = [...this.folders.filter((x) => x.id !== f.id), f];
    this.queueScan(f.id);
  }

  async removeFolder(id: number) {
    if ((await this.run(api.removeFolder(id), "Couldn't remove the folder")) === undefined) return;
    await this.loadLibrary();
    this.schedulePlan();
  }

  /** Scans folders one after the other (all when no id). */
  queueScan(id?: number) {
    const ids = id != null ? [id] : this.folders.map((f) => f.id);
    if (this.scan) {
      this.scan.queue = [...this.scan.queue, ...ids.filter((i) => !this.scan!.queue.includes(i))];
      return;
    }
    this.scan = { queue: ids, folder: "", done: 0, total: 0, report: null };
    void this.scanLoop();
  }

  private async scanLoop() {
    const total: T.ScanReport = { added: 0, updated: 0, removed: 0, unchanged: 0, errors: [] };
    const refresh = setInterval(() => void this.loadLibrary().catch(() => {}), 1500);
    while (this.scan && this.scan.queue.length) {
      const id = this.scan.queue[0];
      const folder = this.folders.find((f) => f.id === id);
      this.scan.folder = folder?.path ?? "";
      this.scan.done = 0;
      this.scan.total = 0;
      try {
        const r = await api.scan(id);
        total.added += r.added;
        total.updated += r.updated;
        total.removed += r.removed;
        total.unchanged += r.unchanged;
        total.errors.push(...r.errors);
      } catch (e) {
        this.say(`Couldn't read ${folder?.path ?? "the folder"}: ${errorText(e)}`, true);
      }
      if (this.scan) this.scan.queue = this.scan.queue.slice(1);
    }
    clearInterval(refresh);
    await this.loadLibrary().catch(() => {});
    this.scan = null;
    if (total.errors.length) this.say(`${total.errors.length} files couldn't be read`, true);
    this.schedulePlan();
  }

  /** A background rescan changed the library: new badges and plan (a scan the UI runs reloads at its end). */
  private async libraryChanged() {
    if (this.scan) return;
    await this.loadLibrary().catch(() => {});
    this.schedulePlan();
  }

  private onScan(p: T.ScanProgress) {
    if (!this.scan) return;
    this.scan.folder = p.folder;
    this.scan.done = p.done;
    this.scan.total = p.total;
  }

  /** Switches an album, playlist or track on or off for the Q2, then refreshes the badges and the plan. */
  async setOnDevice(item: T.Item, on: boolean) {
    if ((await this.run(api.setOnDevice(item, on), "Couldn't change what goes on the Q2")) === undefined) return false;
    if (item.kind === "playlist") this.playlists = await api.playlists();
    this.albums = await api.albums();
    this.schedulePlan();
    void this.previewInSync(item, on);
    return true;
  }

  /** A switch while the active Q2 syncs shows in its queue at once; the sync itself takes it in after the file in
   * flight. */
  private async previewInSync(item: T.Item, on: boolean) {
    const run = this.active ? this.syncs[this.active.device_id] : undefined;
    if (!run?.running || item.kind === "track") return;
    const filter: T.TrackFilter = item.kind === "album" ? { album_id: item.id } : { playlist_id: item.id };
    const tracks = await api.tracks(filter).catch(() => [] as T.TrackView[]);
    if (run.running) run.preview(tracks, on);
  }

  // ---- Podcasts

  async loadPodcasts() {
    const shows = await api.shows();
    this.shows = shows;
    const lists = await Promise.all(shows.map((s) => api.episodes(s.id).catch(() => [] as T.EpisodeView[])));
    const map: Record<number, T.EpisodeView[]> = {};
    shows.forEach((s, i) => (map[s.id] = lists[i]));
    this.episodes = map;
  }

  async reloadShow(id: number) {
    const [shows, eps] = await Promise.all([api.shows(), api.episodes(id)]);
    this.shows = shows;
    this.episodes = { ...this.episodes, [id]: eps };
  }

  // ---- Devices

  async loadDevices() {
    this.devices = await api.devices();
    this.usbCards = await api.usbCards().catch(() => []);
  }

  /** A Q2 plugged in as a USB drive (or ejected): its card listed, the plan made over USB (or Wi-Fi again). */
  async pollUsb() {
    const cards = await api.usbCards().catch(() => this.usbCards);
    if (JSON.stringify(cards) === JSON.stringify(this.usbCards)) return;
    this.usbCards = cards;
    this.schedulePlan(0);
  }

  /** This Q2's card mounted on this computer, or null. */
  usbFor(id: string): T.UsbCard | null {
    return this.usbCards.find((c) => c.device_id === id) ?? null;
  }

  /** Asks every paired Q2 for its status now (the background loop only does so once a minute). */
  async lookForDevices() {
    const ds = this.devices;
    await Promise.all(
      ds.map(async (d) => {
        try {
          const v = await api.deviceStatus(d.device_id);
          this.updateDevice(v);
          if (v.online && !this.hellos[v.device_id]) {
            const h = await api.hello(v.host).catch(() => null);
            if (h) this.hellos = { ...this.hellos, [v.device_id]: h };
          }
        } catch {
          /* stays as listed */
        }
      }),
    );
    this.schedulePlan(0);
  }

  private updateDevice(v: T.DeviceView) {
    const i = this.devices.findIndex((d) => d.device_id === v.device_id);
    if (i >= 0) this.devices[i] = v;
    else this.devices = [...this.devices, v];
  }

  private onDeviceSeen(p: T.DeviceSeen) {
    const d = this.devices.find((x) => x.device_id === p.device_id);
    if (!d) return;
    const wasOnline = d.online;
    d.online = p.online;
    if (p.status) d.status = p.status;
    if (p.online) d.seen_at = Math.floor(Date.now() / 1000);
    const run = this.syncs[p.device_id];
    if (p.online && run?.phase === "dropped") void this.startSync(p.device_id);
    if (p.online !== wasOnline && d.device_id === this.active?.device_id) this.schedulePlan(0);
  }

  async setActive(id: string) {
    if ((await this.run(api.setActive(id))) === undefined) return;
    this.settings = await api.settingsGet();
    await this.loadDevices();
    this.albums = await api.albums();
    this.schedulePlan(0);
  }

  async forget(id: string) {
    if ((await this.run(api.forget(id), "Couldn't forget the Q2")) === undefined) return;
    await this.loadDevices();
    this.plan = null;
    this.albums = await api.albums();
    nav.go({ name: "device" });
  }

  async rename(id: string, name: string) {
    const v = await this.run(api.rename(id, name), "Couldn't rename the Q2");
    if (v) this.updateDevice(v);
  }

  async saveSettings(s: T.Settings) {
    const old = this.settings;
    this.settings = s;
    if ((await this.run(api.settingsSet(s), "Couldn't save the settings")) === undefined) this.settings = old;
  }

  /** Refreshes the active Q2's plan soon (several switches in a row make one request). */
  schedulePlan(delay = 700) {
    clearTimeout(this.planTimer);
    this.planTimer = setTimeout(() => void this.loadPlan(), delay);
  }

  async loadPlan() {
    const d = this.active;
    const usb = d ? this.usbFor(d.device_id) : null;
    if (!d || (!d.online && !usb) || this.syncs[d.device_id]?.running) {
      if (!d) this.plan = null;
      return;
    }
    this.planLoading = true;
    try {
      this.plan = await api.plan(usb ? { via: "usb", root: usb.root } : { via: "wifi", device_id: d.device_id });
      this.planError = null;
    } catch (e) {
      this.planError = errorText(e);
    } finally {
      this.planLoading = false;
    }
  }

  syncFor(id: string): SyncRun {
    let r = this.syncs[id];
    if (!r) {
      this.syncs[id] = new SyncRun(id);
      r = this.syncs[id];
    }
    return r;
  }

  /** Starts a sync over Wi-Fi, or over USB when `usbRoot` is given. Removes are carried out: the caller showed the plan. */
  async startSync(id: string, usbRoot?: string) {
    const run = this.syncFor(id);
    if (run.running) return;
    const target: T.TargetRef = usbRoot ? { via: "usb", root: usbRoot } : { via: "wifi", device_id: id };
    run.begin(target.via, this.plan?.device_id === id ? this.plan : null);
    const d = this.devices.find((x) => x.device_id === id);
    if (d) d.syncing = true;
    try {
      const report = await api.sync(target, { apply_removes: true });
      run.finish(report);
    } catch (e) {
      run.fail(errorText(e));
    }
    if (d) d.syncing = false;
    await this.afterSync();
  }

  private journalTaken(id: string) {
    this.journalTicks = { ...this.journalTicks, [id]: (this.journalTicks[id] ?? 0) + 1 };
    void this.loadLibrary().catch(() => {}); // plays and hearts change the library's lists
    void this.loadPodcasts().catch(() => {});
  }

  /** After a sync: the Q2's status asked again (its card changed), the library, podcasts and plan reloaded. */
  private async afterSync() {
    await Promise.all([this.loadDevices(), this.loadLibrary(), this.loadPodcasts()]).catch(() => {});
    await this.lookForDevices();
  }

  // ---- Firmware

  firmwareFor(id: string): FirmwareRun {
    let r = this.firmware[id];
    if (!r) {
      this.firmware[id] = new FirmwareRun(id);
      r = this.firmware[id];
    }
    return r;
  }

  /** Installs a checked firmware over Wi-Fi; follows it until the Q2 is back (or declined, or it failed). */
  async installFirmware(id: string, file: T.FirmwareFile) {
    const run = this.firmwareFor(id);
    if (run.running) return;
    run.begin("wifi", file, this.hellos[id]?.version ?? null);
    try {
      const report = await api.firmwareInstall(id, file.path);
      if (report.hello) this.hellos = { ...this.hellos, [id]: report.hello };
      run.finish(report);
    } catch (e) {
      run.fail(errorText(e));
    }
    await this.loadDevices().catch(() => {});
    if (run.report?.outcome === "updated") void this.lookForDevices();
  }

  /** Puts a checked firmware on the card mounted at `root`. */
  async copyFirmware(id: string, root: string, file: T.FirmwareFile) {
    const run = this.firmwareFor(id);
    if (run.running) return;
    run.begin("usb", file, this.hellos[id]?.version ?? null);
    try {
      await api.firmwareCopyToCard(root, file.path);
      run.finish(null);
    } catch (e) {
      run.fail(errorText(e));
    }
  }

  async stopFirmware(id: string) {
    const run = this.firmware[id];
    if (!run?.running) return;
    run.stopping = true;
    await this.run(api.firmwareInstallCancel(id));
  }

  async pauseSync(id: string) {
    const run = this.syncs[id];
    if (!run?.running) return;
    run.pausing = true;
    await this.run(api.syncCancel(id));
  }

  async cancelSync(id: string) {
    const run = this.syncs[id];
    if (!run) return;
    if (!run.running) {
      run.dismiss();
      return;
    }
    run.cancelling = true;
    await this.run(api.syncCancel(id));
  }
}

export const app = new AppStore();
