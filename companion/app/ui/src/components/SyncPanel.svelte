<script lang="ts">
  // A running (or paused, or interrupted) sync: overall progress, pause/cancel, the USB hint, the Wi-Fi-dropped
  // banner, and the queue: every file still to go, the one in progress on top (design/companion/Syncing.html).
  import { app } from "../lib/app.svelte";
  import { bytes, left, plural } from "../lib/format";
  import type { SyncRun, QueueFile } from "../lib/sync.svelte";
  import type { DeviceView } from "../lib/types";
  import Cover from "./Cover.svelte";
  import ProgressBar from "./ProgressBar.svelte";

  let { run, device }: { run: SyncRun; device: DeviceView } = $props();

  const name = $derived(device.name);
  const usb = $derived(app.usbCards.find((c) => c.device_id === device.device_id) ?? null);
  const paused = $derived(run.phase === "paused" || run.pausing);
  const pct = $derived(Math.round(run.fraction * 100));
  const headline = $derived.by(() => {
    if (run.pausing) return "Pausing…";
    if (run.cancelling) return "Cancelling…";
    switch (run.phase) {
      case "starting":
        return "Starting…";
      case "journal":
        return `Reading what happened on ${name}…`;
      case "removing":
        return "Making room…";
      case "committing":
        return "Finishing…";
      case "paused":
        return "Paused";
      case "dropped":
        return "Waiting for " + name;
      case "failed":
        return "Sync stopped";
      default:
        return "Syncing";
    }
  });
  const eta = $derived(run.eta);
  const counts = $derived(run.counts);
  const queue = $derived(run.queue);
  const through = $derived(run.through);
  const leftBytes = $derived(queue.filter((f) => f.add).reduce((n, f) => n + f.size - f.done, 0));
  const art = $derived(new Map(app.albums.map((a) => [`${a.artist} – ${a.title}`, a.art])));

  /** A song without its artist when the album says it already ("Artist – Song" in "Artist – Album"). */
  function fileTitle(f: QueueFile): string {
    const i = f.title.indexOf(" – ");
    if (f.kind === "music" && i > 0 && f.group.startsWith(f.title.slice(0, i + 3))) return f.title.slice(i + 3);
    return f.title;
  }
  function fileSub(f: QueueFile): string {
    if (f.kind === "playlist") return "Playlist";
    return f.add ? f.group : `${f.group} · removed from ${name}`;
  }
  function stateText(f: QueueFile): string {
    if (f.state === "failed") return "Failed";
    if (paused || !run.running) return f.state === "waiting" ? "Waiting" : "Paused";
    if (f.state === "sending") return "Sending";
    if (f.state === "removing") return "Removing";
    return "Waiting";
  }
  function sizeText(f: QueueFile): string {
    if (!f.add) return bytes(-f.size);
    if (f.state === "sending" && f.done > 0) return `${bytes(f.done)} of ${bytes(f.size)}`;
    return bytes(f.size);
  }

  async function switchToUsb() {
    if (!usb) return;
    await app.pauseSync(device.device_id);
    const wait = setInterval(() => {
      if (!run.running) {
        clearInterval(wait);
        void app.startSync(device.device_id, usb.root);
      }
    }, 200);
  }
</script>

<div class="grid">
  <div class="left">
    <section class="card progress" aria-label="Sync progress">
      <div class="top">
        <span class="h">{headline}</span>
        <span class="pct tnum">{pct}%</span>
      </div>
      <ProgressBar value={run.fraction} height={10} color={paused || !run.running ? "var(--text-3)" : "var(--accent)"} track="var(--fill)" label="Sync progress" />
      <div class="muted tnum">
        {counts.through} of {counts.total || "…"}
        {#if run.overallTotal}· {bytes(run.overallDone)} of {bytes(run.overallTotal)}{/if}
        {#if paused}· paused{:else if eta != null && run.running}· {left(eta)}{/if}
      </div>
      <div class="buttons">
        {#if run.running}
          <button class="btn btn-light" disabled={run.pausing || run.cancelling} onclick={() => void app.pauseSync(device.device_id)}>Pause</button>
          <button class="btn btn-outline" disabled={run.cancelling} onclick={() => void app.cancelSync(device.device_id)}>Cancel</button>
        {:else}
          <button class="btn btn-light" disabled={!device.online && !usb} onclick={() => void app.startSync(device.device_id)}>Resume</button>
          <button class="btn btn-outline" onclick={() => void app.cancelSync(device.device_id)}>Close</button>
        {/if}
      </div>
      <div class="faint small">Cancel keeps what already arrived. The rest goes once you resume or change something.</div>
    </section>

    {#if run.via === "wifi" && (run.running || paused)}
      <div class="hint">
        <span class="ic" aria-hidden="true"
          ><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
            ><path d="M12 2v14"></path><path d="M9 5l3-3 3 3"></path><path d="M7 10v2a2 2 0 0 0 2 2h3"></path><path d="M17 8v3a2 2 0 0 1-2 2h-3"></path><circle cx="12" cy="19" r="3"></circle></svg
          ></span
        >
        {#if usb}
          <span class="text"><span class="b">{name}'s card is mounted over USB</span><span class="muted small">The same plan carries on over the cable</span></span>
          <button class="btn btn-outline btn-small" onclick={() => void switchToUsb()}>Continue over USB</button>
        {:else}
          <span class="text"><span class="b">Faster over USB: plug {name} in</span><span class="muted small">The same plan carries on over the cable</span></span>
        {/if}
      </div>
    {/if}

    {#if run.phase === "dropped"}
      <div class="banner" role="status">
        <span class="bic" aria-hidden="true"
          ><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"
            ><path d="M5 12.5a10 10 0 0 1 14 0"></path><path d="M8.5 16a5 5 0 0 1 7 0"></path><circle cx="12" cy="19.5" r="1"></circle><path d="M3 3l18 18"></path></svg
          ></span
        >
        <span class="text">
          <span class="b">Wi-Fi dropped · resumes when {name} is back</span>
          <span class="muted small">Stopped at {bytes(run.overallDone)}. Nothing is sent twice.</span>
        </span>
        <button class="btn btn-outline btn-small" onclick={() => void app.startSync(device.device_id)}>Try now</button>
      </div>
    {:else if run.phase === "failed"}
      <div class="banner" role="alert">
        <span class="bic" aria-hidden="true">!</span>
        <span class="text">
          <span class="b">The sync stopped</span>
          <span class="muted small">{run.error}</span>
        </span>
        <button class="btn btn-outline btn-small" onclick={() => void app.startSync(device.device_id)}>Try again</button>
      </div>
    {/if}
  </div>

  <section class="card list" aria-label="Queue">
    <div class="list-head">
      <span class="h2">Queue</span>
      {#if queue.length}<span class="muted tnum">{queue.length} to go{leftBytes ? ` · ${bytes(leftBytes)}` : ""}</span>{/if}
    </div>
    {#if !queue.length}
      <div class="muted small pad">
        {#if run.planned || through.sent || through.removed}Everything is on {name}{run.running ? ", finishing…" : "."}{:else}Working out what goes over…{/if}
      </div>
    {/if}
    <ul>
      {#each queue as f (f.path)}
        <li class:active={f.state === "sending" || f.state === "removing"}>
          <span class="sign" class:add={f.add} aria-label={f.add ? "Goes over" : "Leaves"}>{f.add ? "+" : "−"}</span>
          <span class="thumb">
            {#if f.kind === "playlist"}<span class="pl" aria-hidden="true">P</span>{:else}<Cover art={art.get(f.group) ?? null} title={f.group} radius={5} />{/if}
          </span>
          <span class="body">
            <span class="t ellipsis" title={f.title}>{fileTitle(f)}</span>
            {#if f.state === "sending" || f.state === "removing"}
              <ProgressBar
                value={f.add ? (f.size ? f.done / f.size : 0) : 0}
                height={3}
                width="260px"
                color={paused || !run.running ? "var(--text-3)" : f.add ? "var(--accent)" : "var(--red)"}
              />
            {:else}
              <span class="sub muted small ellipsis">{fileSub(f)}</span>
            {/if}
            {#if f.error}<span class="err small ellipsis" title={f.error}>{f.error}</span>{/if}
          </span>
          <span class="size tnum">{sizeText(f)}</span>
          <span class="state {f.state}" class:quiet={(paused || !run.running) && (f.state === "sending" || f.state === "removing")}>{stateText(f)}</span>
        </li>
      {/each}
    </ul>
    {#if through.sent || through.removed}
      <div class="through small tnum">
        <span class="ok">✓</span>
        {#if through.sent}{plural(through.sent, "file")} sent · {bytes(through.sentBytes)}{/if}{#if through.sent && through.removed} · {/if}{#if through.removed}{plural(
            through.removed,
            "file",
          )} removed{/if}
      </div>
    {/if}
  </section>
</div>

<style>
  .grid {
    display: grid;
    grid-template-columns: minmax(0, 5fr) minmax(0, 7fr);
    gap: 16px;
    align-items: start;
  }
  .left {
    display: flex;
    flex-direction: column;
    gap: 16px;
    min-width: 0;
  }
  .progress {
    padding: 18px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .top {
    display: flex;
    align-items: baseline;
    gap: 10px;
  }
  .h {
    font-weight: 700;
    font-size: 18px;
  }
  .pct {
    margin-left: auto;
    color: var(--text-2);
  }
  .buttons {
    display: flex;
    gap: 10px;
  }
  .small {
    font-size: 12px;
  }
  .hint {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 16px;
    border-radius: 12px;
    background: var(--raised);
    border: 1px solid var(--line);
  }
  .ic {
    width: 32px;
    height: 32px;
    flex: none;
    border-radius: 8px;
    background: var(--fill);
    display: grid;
    place-items: center;
    color: var(--accent);
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .b {
    font-weight: 600;
  }
  .banner {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 14px;
    border-radius: 12px;
    background: rgba(255, 107, 97, 0.1);
    border: 1px solid rgba(255, 107, 97, 0.45);
  }
  .bic {
    width: 28px;
    height: 28px;
    flex: none;
    border-radius: 14px;
    background: rgba(255, 107, 97, 0.18);
    display: grid;
    place-items: center;
    color: var(--red);
    font-weight: 700;
  }
  .list {
    padding: 14px 18px 10px;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  .list-head {
    display: flex;
    justify-content: space-between;
    margin-bottom: 6px;
  }
  .h2 {
    font-weight: 600;
    font-size: 15px;
  }
  .pad {
    padding: 10px 0;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 520px;
    overflow-y: auto;
  }
  li {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: 42px;
    padding: 4px 0;
    border-bottom: 1px solid var(--card);
  }
  li:last-child {
    border-bottom: 0;
  }
  .sign {
    width: 16px;
    flex: none;
    font-weight: 700;
    font-size: 15px;
    text-align: center;
    color: var(--red);
  }
  .sign.add {
    color: var(--green);
  }
  .thumb {
    width: 28px;
    height: 28px;
    flex: none;
  }
  .pl {
    display: grid;
    place-items: center;
    width: 100%;
    height: 100%;
    border-radius: 5px;
    background: #2f86ad;
    color: #fff;
    font-weight: 700;
    font-size: 11px;
  }
  .body {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .t {
    font-weight: 600;
  }
  li:not(.active) .t {
    font-weight: 400;
  }
  .through {
    display: flex;
    gap: 6px;
    padding: 10px 0 4px;
    border-top: 1px solid var(--card);
    color: var(--text-2);
  }
  .ok {
    color: var(--green);
    font-weight: 700;
  }
  .err {
    color: var(--red);
  }
  .size {
    color: var(--text-2);
    font-size: 12px;
    white-space: nowrap;
  }
  .state {
    flex: none;
    width: 92px;
    text-align: right;
    font-size: 12px;
    font-weight: 600;
    color: var(--text-3);
  }
  .state.sent,
  .state.removed {
    color: var(--green);
  }
  .state.sending {
    color: var(--accent);
  }
  .state.removing,
  .state.failed {
    color: var(--red);
  }
  .state.quiet {
    color: var(--text-3);
  }
</style>
