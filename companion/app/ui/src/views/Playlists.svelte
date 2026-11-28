<script lang="ts">
  import { tick } from "svelte";
  import { api, errorText } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import { playlistBadge } from "../lib/badges";
  import { bytes, minutes, plural } from "../lib/format";
  import { listKeys } from "../lib/keys";
  import { nav } from "../lib/nav.svelte";
  import { now } from "../lib/nowplaying.svelte";
  import type { Playlist, TrackView } from "../lib/types";
  import Badge from "../components/Badge.svelte";
  import EmptyState from "../components/EmptyState.svelte";
  import Menu from "../components/Menu.svelte";
  import Mosaic from "../components/Mosaic.svelte";
  import OnPocketSwitch from "../components/OnPocketSwitch.svelte";
  import Page from "../components/Page.svelte";
  import SearchField from "../components/SearchField.svelte";
  import Spinner from "../components/Spinner.svelte";
  import TrackTable from "../components/TrackTable.svelte";

  let { id }: { id?: number | "favourites" } = $props();

  let favourites = $state<TrackView[]>([]);
  let arts = $state<Record<number, (string | null)[]>>({});
  let tracks = $state<TrackView[] | null>(null);
  let error = $state<string | null>(null);
  let renaming = $state(false);
  let newName = $state("");
  let renameInput: HTMLInputElement | undefined = $state();

  const list = $derived(app.playlists.filter((p) => !app.query || p.name.toLowerCase().includes(app.query.toLowerCase())));
  const sel = $derived<number | "favourites">(id ?? list[0]?.id ?? "favourites");
  const cur = $derived<Playlist | null>(typeof sel === "number" ? (app.playlists.find((p) => p.id === sel) ?? null) : null);

  async function loadSide() {
    const all = await api.tracks().catch(() => [] as TrackView[]);
    favourites = all.filter((t) => t.favourite);
    const entries = await Promise.all(
      app.playlists.map(async (p) => [p.id, (await api.tracks({ playlist_id: p.id, limit: 4 }).catch(() => [])).map((t) => t.art)] as const),
    );
    arts = Object.fromEntries(entries);
  }

  async function loadTracks() {
    try {
      const ts = sel === "favourites" ? (await api.tracks()).filter((t) => t.favourite) : await api.tracks({ playlist_id: sel });
      tracks = ts;
      now.remember(ts);
      error = null;
    } catch (e) {
      error = errorText(e);
    }
  }

  $effect(() => {
    void app.playlists;
    void loadSide();
  });
  $effect(() => {
    void sel;
    tracks = null;
    renaming = false;
    void loadTracks();
  });

  async function create() {
    const name = uniqueName("New playlist");
    const pid = await app.run(api.playlistCreate(name, []), "Couldn't make the playlist");
    if (pid == null) return;
    app.playlists = await api.playlists();
    nav.replace({ name: "playlists", id: pid });
    await tick();
    startRename();
  }

  function uniqueName(base: string): string {
    const names = new Set(app.playlists.map((p) => p.name));
    if (!names.has(base)) return base;
    for (let i = 2; ; i++) if (!names.has(`${base} ${i}`)) return `${base} ${i}`;
  }

  async function importM3u() {
    const path = await app.run(api.pickFile("Import a playlist", [{ name: "Playlists", extensions: ["m3u", "m3u8"] }]));
    if (!path) return;
    const r = await app.run(api.importM3u(path), "Couldn't import the playlist");
    if (!r) return;
    app.playlists = await api.playlists();
    nav.replace({ name: "playlists", id: r.playlist_id });
    if (r.missing.length) app.say(`Imported; ${plural(r.missing.length, "song")} in the file aren't in the library`, true);
    else app.say("Imported the playlist");
  }

  async function startRename() {
    if (!cur) return;
    newName = cur.name;
    renaming = true;
    await tick();
    renameInput?.select();
  }

  async function finishRename(save: boolean) {
    if (!renaming || !cur) return;
    renaming = false;
    const n = newName.trim();
    if (!save || !n || n === cur.name) return;
    if ((await app.run(api.playlistRename(cur.id, n), "Couldn't rename the playlist")) === undefined) return;
    app.playlists = await api.playlists();
  }

  async function remove() {
    if (!cur) return;
    const ok = await app.confirm(`Delete “${cur.name}”?`, "The songs stay in your library. If it is on the Q2, it leaves at the next sync.", "Delete");
    if (!ok) return;
    if ((await app.run(api.playlistDelete(cur.id), "Couldn't delete the playlist")) === undefined) return;
    app.playlists = await api.playlists();
    nav.replace({ name: "playlists" });
    app.schedulePlan();
  }

  async function removeTrack(i: number) {
    if (!cur || !tracks) return;
    const ids = tracks.map((t) => t.id).filter((_, j) => j !== i);
    if ((await app.run(api.playlistSetTracks(cur.id, ids), "Couldn't change the playlist")) === undefined) return;
    app.playlists = await api.playlists();
    await loadTracks();
    if (cur.on_device) app.schedulePlan();
  }

  const missing = $derived(tracks ? tracks.filter((t) => t.device === "adding").length : 0);
  const pillSub = $derived.by(() => {
    if (!cur || !tracks) return "";
    const n = plural(tracks.length, "song");
    if (cur.on_device) return missing ? `The playlist and its ${n} · ${missing} arrive at the next sync` : `The playlist and its ${n} · all there`;
    return `Turn on to send its ${n} and the playlist itself`;
  });
  const secs = $derived(tracks ? tracks.reduce((n, t) => n + (t.duration_ms ?? 0) / 1000, 0) : 0);
  const size = $derived(tracks ? tracks.reduce((n, t) => n + t.size, 0) : 0);
</script>

<Page title="Playlists">
  {#snippet right()}
    <SearchField bind:value={app.query} placeholder="Search playlists" label="Search playlists" />
  {/snippet}
  {#snippet columns()}
    <section class="list" aria-label="Playlists" use:listKeys>
      <button class="new" onclick={() => void create()}><span aria-hidden="true">+</span>New playlist</button>
      <div class="caps group">Built in</div>
      <button data-row class="row" class:on={sel === "favourites"} aria-pressed={sel === "favourites"} onclick={() => nav.replace({ name: "playlists", id: "favourites" })}>
        <span class="icon" style:background="#bf4a85" aria-hidden="true">♥</span>
        <span class="text"><span class="name">Favourites</span><span class="sub">{plural(favourites.length, "song")} · hearts from {app.deviceName} too</span></span>
      </button>
      <div class="caps group">Yours</div>
      {#each list as p (p.id)}
        {@const b = playlistBadge(p)}
        <button data-row class="row" class:on={sel === p.id} aria-pressed={sel === p.id} onclick={() => nav.replace({ name: "playlists", id: p.id })}>
          <span class="thumb"><Mosaic arts={arts[p.id] ?? []} title={p.name} /></span>
          <span class="text"><span class="name ellipsis">{p.name}</span><span class="sub">{plural(p.tracks, "song")}</span></span>
          {#if b}<Badge text={b.text} variant={b.variant} title={b.title} />{/if}
        </button>
      {:else}
        <p class="none">{app.query ? "No playlist matches." : "No playlists yet. Make one, or import an M3U file."}</p>
      {/each}
      <button class="btn btn-outline btn-small import" onclick={() => void importM3u()}>Import M3U…</button>
    </section>
  {/snippet}

  {#if sel !== "favourites" && !cur}
    <EmptyState title="No playlist" text="Make a playlist, or import one from an M3U file." />
  {:else}
    <div class="head">
      <span class="art">
        {#if sel === "favourites"}
          <span class="fav" aria-hidden="true">♥</span>
        {:else}
          <Mosaic arts={tracks?.map((t) => t.art) ?? arts[cur!.id] ?? []} title={cur!.name} radius={10} />
        {/if}
      </span>
      <div class="info">
        <div class="kicker">
          {sel === "favourites" ? `PLAYLIST · BUILT IN · HEARTS FROM ${app.deviceName.toUpperCase()} TOO` : cur?.source ? "PLAYLIST · FROM AN M3U FILE" : "PLAYLIST"}
        </div>
        {#if renaming}
          <input
            class="rename"
            aria-label="Playlist name"
            bind:this={renameInput}
            bind:value={newName}
            onkeydown={(e) => {
              if (e.key === "Enter") void finishRename(true);
              if (e.key === "Escape") void finishRename(false);
            }}
            onblur={() => void finishRename(true)}
          />
        {:else}
          <h1>{sel === "favourites" ? "Favourites" : cur!.name}</h1>
        {/if}
        <div class="muted">{tracks ? `${plural(tracks.length, "song")} · ${minutes(secs)} · ${bytes(size)}` : " "}</div>
        <div class="actions">
          <button class="btn btn-light" disabled={!now.available || !tracks?.length} title={now.available ? undefined : now.notReady} onclick={() => now.playTracks(tracks!, 0, cur?.name ?? "Favourites")}>▶ Play</button>
          <button class="btn btn-outline" disabled={!now.available || !tracks?.length} title={now.available ? undefined : now.notReady} onclick={() => now.shuffleTracks(tracks!, cur?.name ?? "Favourites")}>⇄ Shuffle</button>
          {#if cur}
            <OnPocketSwitch
              on={cur.on_device}
              title={cur.on_device ? `On ${app.deviceName}` : `Not on ${app.deviceName}`}
              sub={pillSub}
              onchange={async (v) => {
                if (await app.setOnDevice({ kind: "playlist", id: cur!.id }, v)) await loadTracks();
              }}
            />
            <Menu
              label="More for {cur.name}"
              items={[
                { label: "Rename…", run: () => void startRename() },
                { label: "Delete playlist", danger: true, run: () => void remove() },
              ]}
            />
          {/if}
        </div>
      </div>
    </div>

    {#if error}
      <EmptyState title="Couldn't list the songs" text={error} />
    {:else if !tracks}
      <div class="loading"><Spinner /></div>
    {:else if !tracks.length}
      <EmptyState
        title="No songs yet"
        text={sel === "favourites" ? `Songs you heart here or on ${app.deviceName} show up here.` : "Add songs from an album or the song list: their ••• menu has “Add to”."}
      />
    {:else}
      <TrackTable
        {tracks}
        numbering="index"
        columns={["no", "title", "artist", "album", "state", "time"]}
        extra={(_, i) => (cur ? ["separator", { label: "Remove from this playlist", danger: true, run: () => void removeTrack(i) }] : [])}
        onplay={(i) => now.playTracks(tracks!, i, cur?.name ?? "Favourites")}
        onchanged={() => void loadTracks()}
      />
    {/if}
  {/if}
</Page>

<style>
  .list {
    width: 300px;
    flex: none;
    border-right: 1px solid var(--line);
    overflow: auto;
    padding: 12px 8px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .new {
    margin: 0 2px 10px;
    height: 36px;
    border-radius: 10px;
    border: 1px dashed var(--line-2);
    color: var(--accent);
    font-weight: 600;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    flex: none;
  }
  .new span {
    font-size: 17px;
    line-height: 1;
  }
  .new:hover {
    background: var(--accent-soft);
  }
  .group {
    padding: 4px 10px 6px;
  }
  .group + .row ~ .group,
  .row + .group {
    padding-top: 14px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    padding: 7px 10px;
    border-radius: 10px;
    text-align: left;
  }
  .row:hover {
    background: #1d1d20;
  }
  .row.on {
    background: var(--fill);
  }
  .icon {
    width: 40px;
    height: 40px;
    flex: none;
    border-radius: 6px;
    display: grid;
    place-items: center;
    color: #fff;
    font-size: 17px;
  }
  .thumb {
    width: 40px;
    height: 40px;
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
  .none {
    margin: 4px 10px;
    color: var(--text-3);
    font-size: 12px;
    line-height: 1.4;
  }
  .import {
    margin: 14px 10px 0;
    align-self: flex-start;
  }
  .head {
    display: flex;
    gap: 24px;
    align-items: flex-end;
    flex-wrap: wrap;
    margin-bottom: 20px;
  }
  .art {
    width: 150px;
    height: 150px;
    flex: none;
  }
  .fav {
    display: grid;
    place-items: center;
    width: 100%;
    height: 100%;
    border-radius: 10px;
    background: #bf4a85;
    color: #fff;
    font-size: 54px;
  }
  .info {
    flex: 1;
    min-width: 320px;
    display: flex;
    flex-direction: column;
    gap: 6px;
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
  .rename {
    font-size: 30px;
    font-weight: 700;
    letter-spacing: -0.01em;
    background: var(--fill);
    border: 0;
    border-radius: 8px;
    padding: 0 8px;
    margin-left: -8px;
    outline: 2px solid var(--accent);
  }
  .actions {
    display: flex;
    gap: 10px;
    margin-top: 12px;
    flex-wrap: wrap;
    align-items: center;
  }
  .loading {
    display: grid;
    place-items: center;
    padding: 40px;
  }
</style>
