<script lang="ts">
  import { api, errorText } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import { nav } from "../lib/nav.svelte";
  import { now } from "../lib/nowplaying.svelte";
  import { albumFormat, bytes, commonFolder, minutes, plural } from "../lib/format";
  import type { AlbumDetail } from "../lib/types";
  import Cover from "../components/Cover.svelte";
  import EmptyState from "../components/EmptyState.svelte";
  import OnPocketSwitch from "../components/OnPocketSwitch.svelte";
  import Page from "../components/Page.svelte";
  import Spinner from "../components/Spinner.svelte";
  import TrackTable from "../components/TrackTable.svelte";

  let { id }: { id: number } = $props();
  let detail = $state<AlbumDetail | null>(null);
  let error = $state<string | null>(null);

  async function load() {
    try {
      detail = await api.album(id);
      now.remember(detail.tracks);
      error = null;
    } catch (e) {
      error = errorText(e);
    }
  }
  $effect(() => {
    void id;
    detail = null;
    void load();
  });

  const name = $derived(app.deviceName);
  const pill = $derived.by(() => {
    if (!detail) return { on: false, title: "", sub: "" };
    const { album, tracks } = detail;
    const wanted = tracks.filter((t) => t.wanted).length;
    const there = tracks.filter((t) => t.device === "on").length;
    const adding = tracks.filter((t) => t.device === "adding");
    const leaving = tracks.filter((t) => t.device === "removing").length;
    const on = album.on_device !== "off";
    const title = album.on_device === "on" ? `On ${name}` : album.on_device === "partial" ? `Partly on ${name}` : `Not on ${name}`;
    let sub: string;
    if (on && !app.devices.length) sub = `${plural(wanted, "song")} go over once a Q2 is paired`;
    else if (on && adding.length)
      sub = `${there} of ${wanted} there · ${adding.length} arrive at the next sync (${bytes(adding.reduce((n, t) => n + t.size, 0))})`;
    else if (leaving) sub = `${plural(leaving, "song")} leave at the next sync`;
    else if (on) sub = wanted === tracks.length ? `All ${wanted} there` : `${wanted} of ${tracks.length} songs there`;
    else sub = `Turn on to send ${bytes(album.size)} at the next sync`;
    return { on, title, sub };
  });

  async function setOn(on: boolean) {
    if (!detail) return;
    if (await app.setOnDevice({ kind: "album", id: detail.album.id }, on)) await load();
  }
</script>

<Page title={detail?.album.title ?? "Album"} backLabel="Albums" onback={() => (nav.back.length ? nav.goBack() : nav.go({ name: "albums" }))}>
  {#if error}
    <EmptyState title="Couldn't open the album" text={error}>
      <button class="btn btn-outline" onclick={() => void load()}>Try again</button>
    </EmptyState>
  {:else if !detail}
    <div class="loading"><Spinner label="Loading the album" /></div>
  {:else}
    {@const a = detail.album}
    <div class="head">
      <span class="art"><Cover art={a.art} title={a.title + a.artist} radius={10} /></span>
      <div class="info">
        <div class="kicker">ALBUM{a.year ? ` · ${a.year}` : ""}</div>
        <h1>{a.title}</h1>
        <button class="artist" onclick={() => nav.go({ name: "artists", id: a.artist_id })}>{a.artist}</button>
        <div class="muted">
          {plural(detail.tracks.length, "song")} · {minutes(a.duration_ms / 1000)} · {albumFormat(detail.tracks)} · {bytes(a.size)}
        </div>
        <div class="actions">
          <button class="btn btn-light" disabled={!now.available} title={now.available ? undefined : now.notReady} onclick={() => now.playTracks(detail!.tracks, 0, a.title)}
            >▶ Play</button
          >
          <button class="btn btn-outline" disabled={!now.available} title={now.available ? undefined : now.notReady} onclick={() => now.shuffleTracks(detail!.tracks, a.title)}
            >⇄ Shuffle</button
          >
          <OnPocketSwitch on={pill.on} title={pill.title} sub={pill.sub} onchange={(v) => void setOn(v)} />
        </div>
      </div>
    </div>

    <TrackTable
      tracks={detail.tracks}
      columns={["no", "title", "state", "format", "time"]}
      onplay={(i) => now.playTracks(detail!.tracks, i, a.title)}
      onchanged={() => void load()}
    />
    <p class="foot">
      Files stay where they are: {commonFolder(detail.tracks.map((t) => t.path))} · {name} gets the originals, never converted.
    </p>
  {/if}
</Page>

<style>
  .loading {
    display: grid;
    place-items: center;
    flex: 1;
  }
  .head {
    display: flex;
    gap: 28px;
    align-items: flex-end;
    flex-wrap: wrap;
    margin: 4px 4px 24px;
  }
  .art {
    width: 220px;
    height: 220px;
    flex: none;
  }
  .info {
    flex: 1;
    min-width: 320px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    align-items: flex-start;
  }
  .kicker {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.1em;
    color: var(--text-2);
  }
  h1 {
    font-size: 34px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .artist {
    font-size: 16px;
    color: var(--text);
  }
  .artist:hover {
    color: var(--accent-hover);
  }
  .actions {
    display: flex;
    gap: 10px;
    margin-top: 14px;
    flex-wrap: wrap;
    align-items: center;
  }
  .foot {
    margin: 24px 0 0;
    color: var(--text-3);
    font-size: 12px;
  }
</style>
