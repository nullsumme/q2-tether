// One firmware install (over Wi-Fi) or card copy (over USB) of one Q2, followed from its `firmware:progress` events:
// Uploading N% → Confirm on your Q2 → Installing on the Q2… → how it ended.

import type * as T from "./types";

export type FirmwareStage = "uploading" | "confirm" | "installing" | "copying" | "done" | "failed";

export class FirmwareRun {
  device_id: string;
  via = $state<"wifi" | "usb">("wifi");
  file = $state<T.FirmwareFile | null>(null);
  /** The version installed before. */
  from = $state<string | null>(null);
  stage = $state<FirmwareStage>("uploading");
  /** The last stage it got to (kept when it fails). */
  reached = $state<FirmwareStage>("uploading");
  done = $state(0);
  size = $state(0);
  running = $state(false);
  stopping = $state(false);
  report = $state<T.InstallReport | null>(null);
  error = $state<string | null>(null);

  constructor(device_id: string) {
    this.device_id = device_id;
  }

  begin(via: "wifi" | "usb", file: T.FirmwareFile, from: string | null) {
    this.via = via;
    this.file = file;
    this.from = from;
    this.stage = via === "usb" ? "copying" : "uploading";
    this.reached = this.stage;
    this.done = 0;
    this.size = file.size;
    this.running = true;
    this.stopping = false;
    this.report = null;
    this.error = null;
  }

  onEvent(e: T.FirmwareEvent) {
    switch (e.type) {
      case "checked":
        this.from = e.installed;
        break;
      case "uploading":
      case "copying":
        this.stage = this.reached = e.type;
        this.done = e.done;
        this.size = e.size;
        break;
      case "confirm":
      case "installing":
        this.stage = this.reached = e.type;
        break;
      case "done":
        this.report = e.report;
        break;
    }
  }

  finish(report: T.InstallReport | null) {
    this.report = report ?? this.report;
    this.stage = "done";
    this.running = false;
  }

  fail(error: string) {
    this.error = error;
    this.stage = "failed";
    this.running = false;
  }

  /** 0 – 1 while uploading or copying. */
  get fraction(): number {
    return this.size ? Math.min(1, this.done / this.size) : 0;
  }
}

/** What the confirmation sheet warns about, for a file and the Q2 it goes on. */
export function warnings(file: T.FirmwareFile, name: string, via: "wifi" | "usb"): { text: string; strong: boolean }[] {
  const out: { text: string; strong: boolean }[] = [];
  if (file.flavor === "stock")
    out.push({
      text: `This is Shanling's own firmware. After it, ${name} has no Tether link: syncing and this app stop working with it until you put Tether back on from its card.`,
      strong: true,
    });
  else if (file.flavor === "other")
    out.push({
      text: `${file.version} doesn't look like a Tether or Shanling version. If it has no Tether link, this app can't reach ${name} after it.`,
      strong: true,
    });
  out.push({ text: `Keep ${name} charged or on the charger: it won't install under 16% battery.`, strong: false });
  out.push({
    text:
      via === "usb" || file.flavor === "stock"
        ? `Don't turn ${name} off while it flashes. That takes a few minutes, then it restarts by itself.`
        : `Don't turn ${name} off while it flashes. That takes a few minutes; then it restarts and you turn Sync on.`,
    strong: false,
  });
  return out;
}
