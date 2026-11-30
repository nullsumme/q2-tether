// The podcast rules' choices (design/companion/Podcasts.html) and the little derived facts the list shows.

import type { EpisodeView, Rules } from "./types";

export type Choice = { value: string; label: string };

export function deviceChoices(r: Rules): Choice[] {
  const ns = [...new Set([3, 5, 10, r.device_n])].sort((a, b) => a - b);
  return [
    ...ns.map((n) => ({ value: `latest_unplayed:${n}`, label: `Latest ${n} unplayed` })),
    ...ns.map((n) => ({ value: `latest:${n}`, label: `Latest ${n}` })),
    { value: "all_downloaded", label: "All downloaded" },
    { value: "none", label: "None" },
  ];
}

export function deviceValue(r: Rules): string {
  return r.device === "latest" || r.device === "latest_unplayed" ? `${r.device}:${r.device_n}` : r.device;
}

export function withDevice(r: Rules, v: string): Rules {
  const [d, n] = v.split(":");
  return { ...r, device: d as Rules["device"], device_n: n ? Number(n) : r.device_n };
}

export const playedChoices: Choice[] = [
  { value: "remove", label: "Remove at the next sync" },
  { value: "keep", label: "Keep" },
];

export function localChoices(r: Rules): Choice[] {
  return [
    { value: "download_new", label: "Download new episodes" },
    { value: "stream_only", label: "Stream only" },
    { value: "delete_after_days", label: `Download, delete after ${r.local_days} days` },
  ];
}

/** "daily", "weekly", "monthly" from the gaps between the latest episodes; "" when it can't tell. */
export function frequency(eps: EpisodeView[]): string {
  const ts = eps.map((e) => e.published).filter((t): t is number => t != null).sort((a, b) => b - a).slice(0, 9);
  if (ts.length < 3) return "";
  const gaps = ts.slice(1).map((t, i) => (ts[i] - t) / 86400).sort((a, b) => a - b);
  const mid = gaps[Math.floor(gaps.length / 2)];
  if (mid <= 1.5) return "daily";
  if (mid <= 4) return "a few times a week";
  if (mid <= 9) return "weekly";
  if (mid <= 18) return "every two weeks";
  if (mid <= 40) return "monthly";
  return "";
}

export function episodeTitle(e: EpisodeView): string {
  return e.number != null ? `#${e.number} · ${e.title}` : e.title;
}
