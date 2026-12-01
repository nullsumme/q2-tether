// The next sync's plan, grouped the way the mocks list it: one row per album, show or the playlists.

import { plural } from "./format";
import type { AlbumView, Plan, PlanKind } from "./types";

export type PlanRow = {
  key: string;
  add: boolean;
  kind: PlanKind;
  title: string;
  why: string;
  size: number;
  files: number;
  art: string | null;
};

function kindWord(kind: PlanKind, n: number): string {
  if (kind === "podcast") return n > 1 ? plural(n, "episode") : "Podcast";
  if (kind === "playlist") return n > 1 ? plural(n, "playlist") : "Playlist";
  return n > 1 ? plural(n, "song") : "Song";
}

function topReasons(rs: string[]): string {
  const counts = new Map<string, number>();
  for (const r of rs) counts.set(r, (counts.get(r) ?? 0) + 1);
  const sorted = [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([r]) => r);
  return sorted.length > 2 ? `${sorted[0]}, …` : sorted.join(", ");
}

export function planRows(plan: Plan, albums: AlbumView[]): PlanRow[] {
  const art = new Map(albums.map((a) => [`${a.artist} – ${a.title}`, a.art]));
  const rows: PlanRow[] = [];
  const build = (
    add: boolean,
    items: { kind: PlanKind; size: number; title: string; group: string; reason: string }[],
  ) => {
    const groups = new Map<string, typeof items>();
    for (const it of items) {
      const k = it.kind + "\u0000" + it.group;
      const g = groups.get(k);
      if (g) g.push(it);
      else groups.set(k, [it]);
    }
    for (const [k, g] of groups) {
      const n = g.length;
      const first = g[0];
      const title = n === 1 ? first.title : first.kind === "podcast" ? `${first.group} · ${plural(n, "episode")}` : groupTitle(first.group);
      rows.push({
        key: (add ? "+" : "−") + k,
        add,
        kind: first.kind,
        title,
        why: `${kindWord(first.kind, n)} · ${topReasons(g.map((x) => x.reason))}`,
        size: g.reduce((s, x) => s + x.size, 0),
        files: n,
        art: first.kind === "music" ? (art.get(first.group) ?? null) : null,
      });
    }
  };
  build(true, plan.adds);
  build(
    false,
    plan.removes.map((r) => ({ kind: r.kind, size: r.size, title: r.title ?? r.path, group: r.group ?? r.title ?? r.path, reason: r.reason })),
  );
  return rows;
}

/** "+2 albums · 1 playlist · 3 episodes", "−1 item", or "" when nothing changes. Songs that only come with a
 * playlist count as the playlist, not as their albums. */
export function planSummary(plan: Plan | null): string {
  if (!plan) return "";
  const parts: string[] = [];
  const ownMusic = plan.adds.filter((a) => a.kind === "music" && !a.reason.startsWith("In playlist"));
  const musicGroups = new Set(ownMusic.map((a) => a.group)).size;
  const eps = plan.adds.filter((a) => a.kind === "podcast").length;
  const lists = plan.adds.filter((a) => a.kind === "playlist").length;
  if (musicGroups) parts.push("+" + plural(musicGroups, "album"));
  if (lists) parts.push((parts.length ? "" : "+") + plural(lists, "playlist"));
  if (eps) parts.push((parts.length ? "" : "+") + plural(eps, "episode"));
  if (!parts.length && plan.removes.length) {
    const g = new Set(plan.removes.map((r) => r.group ?? r.path)).size;
    parts.push("−" + plural(g, plan.removes.every((r) => r.kind === "podcast") ? "episode" : "item"));
  }
  return parts.join(" · ");
}

export function planEmpty(plan: Plan | null): boolean {
  return !!plan && !plan.adds.length && !plan.removes.length;
}

/** "Kaito Sora – Bright Lanterns" → "Bright Lanterns": the mocks name an album by its title. */
export function groupTitle(group: string): string {
  const i = group.indexOf(" – ");
  return i > 0 ? group.slice(i + 3) : group;
}
