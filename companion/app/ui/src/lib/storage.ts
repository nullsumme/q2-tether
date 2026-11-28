// The storage bar's segments for a Q2's card: Tether's music, its podcasts, what arrives next, everything else.

import { bytes } from "./format";
import type { Plan, Status } from "./types";

export type Segment = { value: number; color: string; label: string; striped?: boolean };

export function cardSegments(card: Status["card"], podcastBytes: number, plan: Plan | null, striped = true): Segment[] {
  const used = Math.max(0, card.total - card.free);
  const pods = Math.min(podcastBytes, card.managed);
  const music = Math.max(0, card.managed - pods);
  const other = Math.max(0, used - card.managed);
  const arriving = plan ? Math.max(0, Math.min(plan.add_bytes, card.free)) : 0;
  return [
    { value: music, color: "var(--text-2)", label: `Music ${bytes(music)}` },
    { value: pods, color: "var(--purple)", label: `Podcasts ${bytes(pods)}` },
    { value: arriving, color: "var(--accent)", label: `Arriving ${bytes(arriving)}`, striped },
    { value: other, color: "var(--line-2)", label: `Not managed ${bytes(other)}` },
  ];
}

export function storageLabel(card: Status["card"]): string {
  return `Card storage: ${bytes(card.total - card.free)} used of ${bytes(card.total)}`;
}

/** Free space once the plan is carried out. */
export function freeAfter(card: Status["card"], plan: Plan | null): number {
  return plan ? card.free + plan.remove_bytes - plan.add_bytes : card.free;
}

export function linkLabel(via: string): string {
  if (via === "wifi") return "Wi-Fi";
  if (via === "usb") return "USB";
  return via;
}
