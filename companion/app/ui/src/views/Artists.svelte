<script lang="ts">
  import { api } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import type { BadgeInfo } from "../lib/badges";
  import { nav } from "../lib/nav.svelte";
  import { now } from "../lib/nowplaying.svelte";
  import { listKeys } from "../lib/keys";
  import { plural } from "../lib/format";
  import type { AlbumView, Artist } from "../lib/types";
  import AlbumGrid from "../components/AlbumGrid.svelte";
  import Badge from "../components/Badge.svelte";
  import Cover from "../components/Cover.svelte";
  import EmptyState from "../components/EmptyState.svelte";
  import Page from "../components/Page.svelte";
  import SearchField from "../components/SearchField.svelte";
  import Segmented from "../components/Segmented.svelte";

  let { id }: { id?: number } = $props();
  type Filter = "all" | "on" | "off";
  let filter = $state<Filter>("all");

  const byArtist = $derived.by(() => {
    const m = new Map<number, AlbumView[]>();
    for (const a of app.albums) {
      const l = m.get(a.artist_id);
      if (l) l.push(a);
      else m.set(a.artist_id, [a]);
    }
    return m;
  });
  const onPocket = (a: AlbumView) => a.on_device !== "off" || a.on_q2 > 0;
  const albumsOf = (ar: Artist) => byArtist.get(ar.id) ?? [];

  function tag(ar: Artist): BadgeInfo | null {
    const als = albumsOf(ar);
    const adding = als.filter((a) => a.on_device !== "off" && a.on_q2 < a.tracks && app.devices.length).length;
    const on = als.filter(onPocket).length;
    if (adding) return { text: "+" + adding, variant: "accent", title: "Arriving at the next sync" };
    if (on && on === als.length) return { text: "ON Q2", variant: "outline-strong", title: `Every album on ${app.deviceName}` };
    if (on) return { text: `${on} / ${als.length}`, variant: "outline", title: `Some albums on ${app.deviceName}` };
    return null;
  }

  const list = $derived.by(() => {
    const q = app.query.trim().toLowerCase();
    return app.artists.filter((ar) => {
      if (q && !ar.name.toLowerCase().includes(q)) return false;
      if (filter === "all") return true;
      const any = albumsOf(ar).some(onPocket);
      return filter === "on" ? any : !any;
    });
  });
  const cur = $derived(app.artists.find((a) => a.id === id) ?? list[0] ?? null);
  const curAlbums = $derived(cur ? [...albumsOf(cur)].sort((a, b) => (b.year ?? 0) - (a.year ?? 0)) : []);
  const years = $derived.by(() => {
    const ys = curAlbums.map((a) => a.year).filter((y): y is number => y != null).sort();
    if (!ys.length) return "";
    return ys[0] === ys[ys.length - 1] ? String(ys[0]) : `${ys[0]}–${ys[ys.length - 1]}`;
  });
  const onLine = $derived.by(() => {
    const on = curAlbums.filter(onPocket).length;
    const adding = curAlbums.filter((a) => a.on_device !== "off" && a.on_q2 < a.tracks).length;
    return (on ? `${on} on ${app.deviceName}` : `None on ${app.deviceName}`) + (adding && app.devices.length ? ` · ${adding} arriving` : "");
  });

  async function play(shuffle: boolean) {
    if (!cur) return;
    const ts = await app.run(api.tracks({ artist_id: cur.id }));
    if (!ts?.length) return;
    if (shuffle) await now.shuffleTracks(ts, cur.name);
    else await now.playTracks(ts, 0, cur.name);
  }
</script>

<Page title="Artists">
  {#snippet right()}
    <Segmented
      label="Show"
      value={filter}
      options={[
        { value: "all", label: "All" },
        { value: "on", label: "On Q2" },
        { value: "off", label: "Not on Q2" },
      ]}
      onchange={(v) => (filter = v)}
    />
    <SearchField bind:value={app.query} />
  {/snippet}
  {#snippet columns()}
    <section class="list" aria-label="Artists" use:listKeys>
      <div class="list-head muted"><span>{plural(list.length, "artist")}</span><span>A–Z</span></div>
      {#each list as ar (ar.id)}
        {@const als = albumsOf(ar)}
        {@const t = tag(ar)}
        <button data-row class="row" aria-pressed={cur?.id === ar.id} class:on={cur?.id === ar.id} onclick={() => nav.replace({ name: "artists", id: ar.id })}>
          <span class="pic"><Cover art={als[0]?.art} title={ar.name} round /></span>
          <span class="text">
            <span class="name ellipsis">{ar.name}</span>
            <span class="sub">{plural(ar.albums, "album")} · {plural(ar.tracks, "song")}</span>
          </span>
          {#if t}<Badge text={t.text} variant={t.variant} title={t.title} />{/if}
        </button>
      {/each}
    </section>
  {/snippet}

  {#if !cur}
    <EmptyState title={app.artists.length ? "No artist matches" : "No artists yet"} text={app.artists.length ? "" : "Add a music folder to see your artists here."} />
  {:else}
    <div class="head">
      <span class="big"><Cover art={curAlbums[0]?.art} title={cur.name} round /></span>
      <div class="info">
        <div class="kicker">ARTIST</div>
        <h1>{cur.name}</h1>
        <div class="muted">{plural(cur.albums, "album")} · {plural(cur.tracks, "song")}{years ? ` · ${years}` : ""}</div>
        <div class="actions">
          <button class="btn btn-light" disabled={!now.available} title={now.available ? undefined : now.notReady} onclick={() => void play(false)}>▶ Play</button>
          <button class="btn btn-outline" disabled={!now.available} title={now.available ? undefined : now.notReady} onclick={() => void play(true)}>⇄ Shuffle</button>
        </div>
      </div>
    </div>
    <div class="sub-head">
      <h2>Albums</h2>
      <span class="muted">{onLine}</span>
    </div>
    <AlbumGrid
      albums={curAlbums}
      min={160}
      meta={(a) => [a.year, plural(a.tracks, "song")].filter(Boolean).join(" · ")}
      onopen={(a) => nav.go({ name: "album", id: a.id })}
    />
  {/if}
</Page>

<style>
  .list {
    width: 320px;
    flex: none;
    border-right: 1px solid var(--line);
    overflow: auto;
    padding: 12px 8px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .list-head {
    padding: 2px 10px 8px;
    display: flex;
    justify-content: space-between;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    padding: 8px 10px;
    border-radius: 10px;
    text-align: left;
    color: var(--text);
  }
  .row:hover {
    background: #1d1d20;
  }
  .row.on {
    background: var(--fill);
  }
  .pic {
    width: 44px;
    height: 44px;
    flex: none;
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .name {
    font-weight: 600;
  }
  .sub {
    color: var(--text-2);
    font-size: 12px;
    margin-top: 2px;
  }
  .head {
    display: flex;
    gap: 22px;
    align-items: center;
    flex-wrap: wrap;
    margin-bottom: 22px;
  }
  .big {
    width: 112px;
    height: 112px;
    flex: none;
  }
  .info {
    flex: 1;
    min-width: 260px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .kicker {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.1em;
    color: var(--text-2);
  }
  h1 {
    font-size: 30px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .actions {
    display: flex;
    gap: 10px;
    margin-top: 12px;
  }
  .sub-head {
    display: flex;
    align-items: baseline;
    gap: 12px;
    margin-bottom: 16px;
  }
  h2 {
    font-size: 17px;
    font-weight: 700;
  }
</style>
