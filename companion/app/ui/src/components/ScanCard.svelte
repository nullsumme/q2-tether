<script lang="ts">
  // "Reading 2,311 songs…": the scan's progress, the covers found so far, the folder being read.
  import { app } from "../lib/app.svelte";
  import { left, plural, tilde } from "../lib/format";
  import Cover from "./Cover.svelte";
  import ProgressBar from "./ProgressBar.svelte";

  let started = { t: 0, done: 0, folder: "" };
  const s = $derived(app.scan);
  const remaining = $derived.by(() => {
    if (!s || !s.total || s.done < 20) return null;
    if (started.folder !== s.folder) started = { t: Date.now(), done: s.done, folder: s.folder };
    const dt = (Date.now() - started.t) / 1000;
    const rate = (s.done - started.done) / dt;
    if (!(rate > 0) || dt < 2) return null;
    return (s.total - s.done) / rate;
  });
  const songs = $derived(app.albums.reduce((n, a) => n + a.tracks, 0));
</script>

{#if s}
  <div class="scan" role="status" aria-label="Reading your music">
    <div class="top">
      <span class="h">{s.total ? `Reading ${s.total.toLocaleString("en-US")} files…` : "Looking for music…"}</span>
      {#if s.total}<span class="n tnum">{s.done.toLocaleString("en-US")}</span>{/if}
      {#if remaining != null}<span class="left">{left(remaining)}</span>{/if}
    </div>
    <ProgressBar value={s.total ? s.done / s.total : 0} />
    <div class="found">
      <div class="covers" aria-hidden="true">
        {#each app.albums.slice(0, 7) as a (a.id)}
          <span class="c"><Cover art={a.art} title={a.title + a.artist} radius={5} /></span>
        {/each}
      </div>
      <span class="muted small">
        {plural(app.albums.length, "album")} so far · covers and tags fill in as they are read.
      </span>
    </div>
    <div class="faint small ellipsis">Now: {tilde(s.folder)}</div>
  </div>
{:else if app.albums.length}
  <div class="scan done" role="status">
    <div class="top"><span class="h">Found {plural(app.albums.length, "album")} · {plural(songs, "song")}</span></div>
    <div class="found">
      <div class="covers" aria-hidden="true">
        {#each app.albums.slice(0, 7) as a (a.id)}
          <span class="c"><Cover art={a.art} title={a.title + a.artist} radius={5} /></span>
        {/each}
      </div>
    </div>
  </div>
{/if}

<style>
  .scan {
    padding: 16px;
    border-radius: 12px;
    background: var(--card);
    border: 1px solid var(--line);
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .top {
    display: flex;
    align-items: baseline;
    gap: 10px;
  }
  .h {
    font-weight: 700;
    font-size: 15px;
  }
  .n {
    color: var(--accent);
    font-weight: 600;
  }
  .left {
    margin-left: auto;
    color: var(--text-2);
    font-size: 12px;
  }
  .found {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .covers {
    display: flex;
    gap: 6px;
  }
  .c {
    width: 34px;
    height: 34px;
  }
  .small {
    font-size: 12px;
    line-height: 1.35;
  }
</style>
