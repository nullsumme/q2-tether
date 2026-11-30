// Formatting for sizes, times and dates, in the mocks' style ("1.1 GB", "4:55", "5 h ago").

import type { TrackView } from "./types";

export function bytes(n: number | null | undefined): string {
  if (n == null) return "–";
  const a = Math.abs(n);
  const sign = n < 0 ? "−" : "";
  if (a >= 1e9) return `${sign}${(a / 1e9).toFixed(1)} GB`;
  if (a >= 1e6) return `${sign}${Math.round(a / 1e6)} MB`;
  if (a >= 1e3) return `${sign}${Math.round(a / 1e3)} KB`;
  return `${sign}${a} B`;
}

/** "4:55", or "1:02:10" past an hour. */
export function clock(seconds: number | null | undefined): string {
  if (seconds == null || !isFinite(seconds)) return "–:––";
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

export function trackTime(ms: number | null | undefined): string {
  return ms == null ? "–:––" : clock(ms / 1000);
}

/** "47 min", "1 h 12 min". */
export function minutes(seconds: number): string {
  const m = Math.round(seconds / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

export function plural(n: number, word: string, many?: string): string {
  return `${n.toLocaleString("en-US")} ${n === 1 ? word : (many ?? word + "s")}`;
}

/** "just now", "12 min ago", "5 h ago", "yesterday", "3 days ago", "28 Nov". */
export function ago(unix: number | null | undefined, now = Date.now() / 1000): string {
  if (unix == null) return "never";
  const d = now - unix;
  if (d < 60) return "just now";
  if (d < 3600) return `${Math.floor(d / 60)} min ago`;
  if (d < 86400) return `${Math.floor(d / 3600)} h ago`;
  if (d < 2 * 86400) return "yesterday";
  if (d < 7 * 86400) return `${Math.floor(d / 86400)} days ago`;
  return day(unix);
}

export function day(unix: number): string {
  const dt = new Date(unix * 1000);
  const sameYear = dt.getFullYear() === new Date().getFullYear();
  return dt.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}

/** Episode dates as the mock writes them: "Today", "Mon", "Last week", "3 weeks ago", then the date. */
export function published(unix: number | null, now = Date.now() / 1000): string {
  if (unix == null) return "";
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const start = today.getTime() / 1000;
  if (unix >= start) return "Today";
  if (unix >= start - 86400) return "Yesterday";
  const days = (now - unix) / 86400;
  if (days < 7) return new Date(unix * 1000).toLocaleDateString("en-GB", { weekday: "short" });
  if (days < 14) return "Last week";
  if (days < 35) return `${Math.floor(days / 7)} weeks ago`;
  return day(unix);
}

/** The format badge: "FLAC 24/96", "ALAC 24/48", "AAC", "MP3". m4a with a bit depth is ALAC, without is AAC. */
export function formatBadge(t: Pick<TrackView, "format" | "bit_depth" | "sample_rate">): string {
  const ext = t.format.toLowerCase();
  let name = ext.toUpperCase();
  if (ext === "m4a" || ext === "mp4") name = t.bit_depth ? "ALAC" : "AAC";
  if (ext === "aif" || ext === "aiff") name = "AIFF";
  const lossless = ["FLAC", "ALAC", "WAV", "AIFF", "APE", "WV", "DSF", "DFF"].includes(name);
  if (lossless && t.bit_depth && t.sample_rate) {
    const k = t.sample_rate / 1000;
    return `${name} ${t.bit_depth}/${Number.isInteger(k) ? k : k.toFixed(1)}`;
  }
  return name;
}

/** The common format of an album's tracks, or "Mixed formats". */
export function albumFormat(tracks: TrackView[]): string {
  const set = new Set(tracks.map(formatBadge));
  if (set.size === 0) return "";
  return set.size === 1 ? [...set][0] : "Mixed formats";
}

/** The folder all paths share ("/Users/me/Music/Artist/Album"), with the home folder as "~". */
export function commonFolder(paths: string[]): string {
  if (!paths.length) return "";
  const parts = paths.map((p) => p.split("/").slice(0, -1));
  const first = parts[0];
  let n = first.length;
  for (const p of parts) {
    let i = 0;
    while (i < n && i < p.length && p[i] === first[i]) i++;
    n = i;
  }
  return tilde(first.slice(0, n).join("/") || "/");
}

export function tilde(path: string): string {
  const m = path.match(/^\/Users\/[^/]+/);
  return m ? "~" + path.slice(m[0].length) : path;
}

/** A stable colour from a string, for art placeholders (dark, muted). */
export function tint(s: string): string {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return `hsl(${h % 360} 32% 24%)`;
}
export function tintLight(s: string): string {
  let h = 7;
  for (let i = 0; i < s.length; i++) h = (h * 37 + s.charCodeAt(i)) >>> 0;
  return `hsl(${h % 360} 45% 62%)`;
}

/** "less than a minute left", "about 4 min left", "about 1 h 10 min left". */
export function left(seconds: number): string {
  if (seconds < 60) return "less than a minute left";
  return `about ${minutes(seconds)} left`;
}
