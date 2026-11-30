<script lang="ts">
  // A table of songs with their ON POCKET state (design/companion/Album.html, Playlists.html). Enter or a double click
  // plays from that song; the state cell switches the song on or off for the Q2; the ••• menu adds it to a playlist.
  import { api } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import { trackState } from "../lib/badges";
  import { formatBadge, trackTime } from "../lib/format";
  import { listKeys } from "../lib/keys";
  import { now } from "../lib/nowplaying.svelte";
  import { track } from "../lib/player";
  import type { TrackView } from "../lib/types";
  import Menu, { type MenuItem } from "./Menu.svelte";

  type Col = "no" | "title" | "artist" | "album" | "state" | "format" | "time";

  let { tracks, columns, numbering = "track", label = "Songs", extra = () => [], onplay, onchanged }: {
    tracks: TrackView[];
    columns: Col[];
    /** "track": the track number; "index": the row's place. */
    numbering?: "track" | "index";
    label?: string;
    /** More menu entries for a row (a playlist adds "Remove from this playlist"). */
    extra?: (t: TrackView, i: number) => MenuItem[];
    onplay: (i: number) => void;
    /** After a song was switched on or off. */
    onchanged: () => void;
  } = $props();

  const widths: Record<Col, string> = {
    no: "36px",
    title: "minmax(0, 2fr)",
    artist: "minmax(0, 1.4fr)",
    album: "minmax(0, 1.4fr)",
    state: "120px",
    format: "90px",
    time: "56px",
  };
  const heads: Record<Col, string> = {
    no: "#",
    title: "Title",
    artist: "Artist",
    album: "Album",
    state: "On " + app.deviceName,
    format: "Format",
    time: "Time",
  };
  const template = $derived(columns.map((c) => widths[c]).join(" ") + " 32px");
  let focused = $state(0);
  const multiDisc = $derived(new Set(tracks.map((t) => t.disc_no ?? 1)).size > 1);

  async function toggle(t: TrackView) {
    if (await app.setOnDevice({ kind: "track", id: t.id }, !t.wanted)) onchanged();
  }

  async function addTo(p: { id: number; name: string }, t: TrackView) {
    const cur = await app.run(api.tracks({ playlist_id: p.id }));
    if (!cur) return;
    const ok = await app.run(api.playlistSetTracks(p.id, [...cur.map((x) => x.id), t.id]), "Couldn't add the song");
    if (ok === undefined) return;
    app.playlists = await api.playlists();
    app.say(`Added “${t.title}” to ${p.name}`);
  }

  async function newList(t: TrackView) {
    const id = await app.run(api.playlistCreate(t.title, [t.id]), "Couldn't make the playlist");
    if (id == null) return;
    app.playlists = await api.playlists();
    app.say(`Made the playlist “${t.title}”`);
  }

  function menu(t: TrackView, i: number): MenuItem[] {
    const lists: MenuItem[] = app.playlists.map((p) => ({ label: `Add to “${p.name}”`, run: () => void addTo(p, t) }));
    return [
      { label: "Play", run: () => onplay(i), disabled: !now.available },
      { label: t.wanted ? `Keep off ${app.deviceName}` : `Put on ${app.deviceName}`, run: () => void toggle(t) },
      "separator",
      ...(lists.length ? lists : [{ label: "No playlists yet", run: () => {}, disabled: true }]),
      { label: "New playlist with this song", run: () => void newList(t) },
      ...extra(t, i),
    ];
  }

  function rowKey(e: KeyboardEvent, i: number) {
    if (e.key === "Enter" && e.target === e.currentTarget) {
      e.preventDefault();
      onplay(i);
    }
  }
</script>

<div class="table" role="table" aria-label={label} use:listKeys={"[data-row]"}>
  <div class="row head" role="row" style:grid-template-columns={template}>
    {#each columns as c (c)}
      <span role="columnheader" class:right={c === "time"}>{heads[c].toUpperCase()}</span>
    {/each}
    <span role="columnheader"><span class="sr-only">Actions</span></span>
  </div>
  {#each tracks as t, i (t.id)}
    {@const st = trackState(t.device, app.deviceName)}
    {@const playing = now.isCurrent(track(t.id))}
    {#if multiDisc && numbering === "track" && (i === 0 || (tracks[i - 1].disc_no ?? 1) !== (t.disc_no ?? 1))}
      <div class="disc caps" role="row"><span role="cell">Disc {t.disc_no ?? 1}</span></div>
    {/if}
    <div
      class="row"
      role="row"
      data-row
      data-space-plays
      tabindex={i === focused ? 0 : -1}
      style:grid-template-columns={template}
      onfocus={() => (focused = i)}
      ondblclick={() => onplay(i)}
      onkeydown={(e) => rowKey(e, i)}
      aria-current={playing ? "true" : undefined}
    >
      {#each columns as c (c)}
        {#if c === "no"}
          <span role="cell" class="faint tnum">
            {#if playing}<span class="eq" aria-label="Playing">▶</span>{:else}{numbering === "index" ? i + 1 : (t.track_no ?? "")}{/if}
          </span>
        {:else if c === "title"}
          <span role="cell" class="ellipsis title" class:playing>{t.title}</span>
        {:else if c === "artist"}
          <span role="cell" class="ellipsis muted">{t.artist}</span>
        {:else if c === "album"}
          <span role="cell" class="ellipsis muted">{t.album}</span>
        {:else if c === "state"}
          <span role="cell">
            <button
              class="state {st.tone}"
              role="switch"
              aria-checked={t.wanted}
              aria-label="{t.title}: {st.text}. {t.wanted ? 'Switch off' : 'Switch on'} for {app.deviceName}"
              title={t.wanted ? `Click to keep this song off ${app.deviceName}` : `Click to put this song on ${app.deviceName}`}
              onclick={() => void toggle(t)}>{st.text}</button
            >
          </span>
        {:else if c === "format"}
          <span role="cell" class="faint ellipsis">{formatBadge(t)}</span>
        {:else if c === "time"}
          <span role="cell" class="right muted tnum">{trackTime(t.duration_ms)}</span>
        {/if}
      {/each}
      <span role="cell" class="more"><Menu label="More for {t.title}" items={menu(t, i)} /></span>
    </div>
  {/each}
</div>

<style>
  .table {
    display: flex;
    flex-direction: column;
  }
  .row {
    display: grid;
    gap: 12px;
    align-items: center;
    height: 40px;
    padding: 0 12px;
    border-radius: 8px;
  }
  .row:not(.head):hover,
  .row:not(.head):focus-within {
    background: var(--fill);
  }
  .row:focus-visible {
    box-shadow: inset 0 0 0 2px var(--accent);
    border-radius: 8px;
  }
  .head {
    height: auto;
    padding: 0 12px 8px;
    border-bottom: 1px solid var(--line);
    border-radius: 0;
    color: var(--text-3);
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.08em;
    margin-bottom: 4px;
  }
  .disc {
    padding: 14px 12px 6px;
  }
  .right {
    text-align: right;
  }
  .title {
    font-weight: 500;
  }
  .title.playing {
    color: var(--accent);
    font-weight: 600;
  }
  .eq {
    color: var(--accent);
    font-size: 10px;
  }
  .state {
    font-size: 12px;
    padding: 2px 6px;
    margin-left: -6px;
    border-radius: 6px;
    text-align: left;
  }
  .state:hover {
    background: var(--fill-2);
  }
  .state.on {
    color: var(--text-2);
  }
  .state.accent {
    color: var(--accent);
  }
  .state.red {
    color: var(--red);
  }
  .state.off {
    color: var(--text-3);
  }
  .more {
    display: flex;
    justify-content: flex-end;
    opacity: 0;
  }
  .row:hover .more,
  .row:focus-within .more {
    opacity: 1;
  }
</style>
