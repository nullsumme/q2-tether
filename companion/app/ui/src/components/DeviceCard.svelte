<script lang="ts">
  // The sidebar's device card: the active Q2, its storage, what is on its way to it (it syncs by itself over Wi-Fi;
  // "Sync over USB" when its card is on this computer).
  import { app } from "../lib/app.svelte";
  import { nav } from "../lib/nav.svelte";
  import { bytes, ago } from "../lib/format";
  import { computer } from "../lib/platform";
  import { planEmpty, planSummary } from "../lib/plan";
  import { cardSegments, linkLabel, storageLabel } from "../lib/storage";
  import DeviceGlyph from "./DeviceGlyph.svelte";
  import ProgressBar from "./ProgressBar.svelte";
  import StorageBar from "./StorageBar.svelte";

  const d = $derived(app.active);
  const run = $derived(app.activeSync);
  const syncing = $derived(!!run?.running || !!d?.syncing);
  const status = $derived(d?.status ?? null);
  const plan = $derived(app.plan && d && app.plan.device_id === d.device_id ? app.plan : null);
  const summary = $derived(planSummary(plan));

  // The card on this computer as a USB drive (the Q2 lent it): synced over USB, by hand.
  const usb = $derived(d ? app.usbFor(d.device_id) : null);
  const overUsb = $derived(!!usb && (!d?.online || d?.status?.card.present === false));

  function syncOverUsb() {
    if (d && usb) void app.startSync(d.device_id, usb.root);
  }
</script>

{#if !d}
  <div class="card-dev">
    <div class="row">
      <DeviceGlyph empty />
      <div class="who">
        <div class="name">No Q2 paired</div>
        <div class="sub">Pair one to choose what goes on it</div>
      </div>
    </div>
    <button class="btn btn-outline btn-small wide" onclick={() => (nav.go({ name: "device" }), (nav.pairing = true))}
      >Pair a Q2…</button
    >
  </div>
{:else}
  <div class="card-dev">
    <button class="row link" onclick={() => nav.go({ name: "device", id: d.device_id })} aria-label="{d.name}: open the device page">
      <DeviceGlyph />
      <div class="who">
        <div class="name ellipsis">{d.name}</div>
        <div class="sub">
          <span class="dot" class:on={d.online}></span>
          {#if d.online && status}
            {linkLabel(status.link.via)}{status.battery != null ? ` · ${status.battery}%` : ""}{status.charging ? " · charging" : ""}
          {:else}
            Offline · seen {ago(d.seen_at)}
          {/if}
        </div>
      </div>
    </button>
    {#if status?.card.present}
      <StorageBar segments={cardSegments(status.card, app.podcastBytes, plan, false)} total={status.card.total} label={storageLabel(status.card)} />
      <div class="line">
        <span>{bytes(status.card.free)} free</span>
        {#if syncing && run}
          <span class="accent tnum">{Math.round(run.fraction * 100)}%</span>
        {:else if summary}
          <span class="accent ellipsis" title={summary}>{summary}</span>
        {/if}
      </div>
    {:else if app.usbFor(d.device_id)}
      <div class="line">
        <span>Card on this {computer} (USB)</span>
        {#if syncing && run}
          <span class="accent tnum">{Math.round(run.fraction * 100)}%</span>
        {:else if summary}
          <span class="accent ellipsis" title={summary}>{summary}</span>
        {/if}
      </div>
    {:else if status && !status.card.present}
      <div class="line"><span class="warn">No card in the Q2</span></div>
    {/if}
    {#if syncing && run}
      <ProgressBar value={run.fraction} height={4} />
      <button class="btn btn-outline btn-small wide" onclick={() => nav.go({ name: "device", id: d.device_id })}>Syncing…</button>
    {:else if !d.online && !app.usbFor(d.device_id)}
      <button class="btn btn-outline btn-small wide" onclick={() => void app.lookForDevices()}>Look again</button>
    {:else if planEmpty(plan)}
      <button class="btn btn-outline btn-small wide" disabled>Up to date</button>
    {:else if overUsb}
      <button class="btn btn-primary btn-small wide" disabled={!plan} onclick={syncOverUsb}>
        {plan ? `Sync over USB · ${bytes(plan.add_bytes)}` : "Checking…"}
      </button>
    {:else if run?.phase === "paused"}
      <button class="btn btn-outline btn-small wide" onclick={() => nav.go({ name: "device", id: d.device_id })}>Paused</button>
    {:else}
      <button class="btn btn-outline btn-small wide" disabled>{plan && !plan.fits ? "Doesn't fit" : "Sending…"}</button>
    {/if}
  </div>
{/if}

<style>
  .card-dev {
    margin-top: auto;
    padding: 12px;
    border-radius: 12px;
    background: var(--card);
    border: 1px solid var(--line);
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 10px;
    text-align: left;
    width: 100%;
  }
  .link:hover .name {
    color: var(--accent-hover);
  }
  .who {
    flex: 1;
    min-width: 0;
  }
  .name {
    font-weight: 600;
  }
  .sub {
    color: var(--text-2);
    font-size: 12px;
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .dot {
    width: 7px;
    height: 7px;
    border-radius: 4px;
    background: var(--text-3);
    flex: none;
  }
  .dot.on {
    background: var(--green);
  }
  .line {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    white-space: nowrap;
    font-size: 12px;
    color: var(--text-2);
  }
  .accent {
    color: var(--accent);
  }
  .warn {
    color: var(--red);
  }
  .wide {
    width: 100%;
    height: 32px;
  }
</style>
