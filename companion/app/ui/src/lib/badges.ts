// The badges on album covers and list rows, from the selections and what is on the active Q2 (design/companion/Main.html).

import type { AlbumView, DeviceState, EpisodeView, Playlist } from "./types";

export type BadgeVariant = "dark" | "accent" | "red" | "outline" | "outline-strong" | "outline-accent" | "outline-red" | "faint" | "green";
export type BadgeInfo = { text: string; variant: BadgeVariant; title: string };

/** ON Q2 · + ADDING · 5 / 11 · LEAVING, or nothing. */
export function albumBadge(a: AlbumView, hasDevice: boolean): BadgeInfo | null {
  if (a.on_device === "off") {
    return a.on_q2 > 0 ? { text: "LEAVING", variant: "red", title: "Leaves the Q2 at the next sync" } : null;
  }
  if (!hasDevice) return { text: "ON Q2", variant: "dark", title: "Goes to the Q2 once one is paired" };
  if (a.on_device === "on") {
    if (a.on_q2 >= a.tracks) return { text: "ON Q2", variant: "dark", title: "On the Q2" };
    return {
      text: "+ ADDING",
      variant: "accent",
      title: a.on_q2 ? `${a.on_q2} of ${a.tracks} songs there · the rest go at the next sync` : "Goes to the Q2 at the next sync",
    };
  }
  // partial: some songs switched on
  if (a.on_q2 === 0) return { text: "+ ADDING", variant: "accent", title: "Some songs go to the Q2 at the next sync" };
  return { text: `${a.on_q2} / ${a.tracks}`, variant: "dark", title: "Some songs on the Q2" };
}

/** The song rows' ON POCKET column. */
export function trackState(s: DeviceState, name: string): { text: string; tone: "on" | "accent" | "red" | "off" } {
  switch (s) {
    case "on":
      return { text: `On ${name}`, tone: "on" };
    case "adding":
      return { text: "Arriving", tone: "accent" };
    case "removing":
      return { text: "Leaving", tone: "red" };
    default:
      return { text: `Not on ${name}`, tone: "off" };
  }
}

export function playlistBadge(p: Playlist): BadgeInfo | null {
  return p.on_device ? { text: "ON Q2", variant: "outline-strong", title: "On the Q2" } : null;
}

/** NEW · ARRIVING, ON POCKET, PLAYED · LEAVING, PLAYED, NEW (design/companion/Podcasts.html). */
export function episodeTag(e: EpisodeView, isNew: boolean, name: string): BadgeInfo | null {
  const pocket = name.toUpperCase();
  const prefix = isNew ? "NEW · " : "";
  switch (e.device) {
    case "adding":
      return { text: prefix + "ARRIVING", variant: "outline-accent", title: `Goes to ${name} at the next sync` };
    case "on":
      return { text: prefix + "ON " + pocket, variant: "outline", title: `On ${name}` };
    case "removing":
      return { text: (e.played ? "PLAYED · " : "") + "LEAVING", variant: "outline-red", title: `Leaves ${name} at the next sync` };
  }
  if (isNew) return { text: "NEW", variant: "accent", title: "New this week" };
  if (e.played) return { text: "PLAYED", variant: "faint", title: "Played" };
  return null;
}
