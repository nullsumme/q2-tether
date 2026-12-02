<script lang="ts">
  // The sidebar: library pages, podcasts, and the device card (or, on device pages, the paired Q2s).
  import { app } from "../lib/app.svelte";
  import { nav, type Route } from "../lib/nav.svelte";
  import { listKeys } from "../lib/keys";
  import DeviceCard from "./DeviceCard.svelte";
  import { getVersion } from "@tauri-apps/api/app";

  /** The protocol versions this app speaks (core's PROTOCOL_OLDEST..PROTOCOL_VERSION, protocol.md's Versioning). */
  const PROTOCOLS = "1";
  let version = $state("");
  getVersion().then((v) => (version = v)).catch(() => {});

  type Entry = { route: Route; section: string; label: string; glyph: string; tint: string; count?: string };

  const songs = $derived(app.albums.reduce((n, a) => n + a.tracks, 0));
  const fmt = (n: number) => (n ? n.toLocaleString("en-US") : "");
  const library = $derived<Entry[]>([
    { route: { name: "albums" }, section: "albums", label: "Albums", glyph: "A", tint: "#c9762a", count: fmt(app.albums.length) },
    { route: { name: "artists" }, section: "artists", label: "Artists", glyph: "A", tint: "#c0455b", count: fmt(app.artists.length) },
    { route: { name: "songs" }, section: "songs", label: "Songs", glyph: "S", tint: "#bf4a85", count: fmt(songs) },
    { route: { name: "playlists" }, section: "playlists", label: "Playlists", glyph: "P", tint: "#2f86ad", count: fmt(app.playlists.length) },
    { route: { name: "folders" }, section: "folders", label: "Folders", glyph: "F", tint: "#5d6470" },
  ]);
  const onDevicePage = $derived(nav.section === "device");
</script>

<nav class="side" aria-label="Sidebar" use:listKeys={"a[data-row], button[data-row]"}>
  <div class="group">
    <div class="caps head">Library</div>
    {#each library as e (e.section)}
      <button data-row class="item" class:on={nav.section === e.section} aria-current={nav.section === e.section ? "page" : undefined} onclick={() => nav.go(e.route)}>
        <span class="glyph" style:background={e.tint} aria-hidden="true">{e.glyph}</span>
        <span class="label">{e.label}</span>
        <span class="count tnum">{e.count ?? ""}</span>
      </button>
    {/each}
  </div>
  <div class="group">
    <div class="caps head">Podcasts</div>
    <button data-row class="item" class:on={nav.section === "podcasts"} aria-current={nav.section === "podcasts" ? "page" : undefined} onclick={() => nav.go({ name: "podcasts" })}>
      <span class="glyph" style:background="var(--purple)" aria-hidden="true">P</span>
      <span class="label">Shows</span>
      {#if app.newEpisodes}
        <span class="new">{app.newEpisodes} NEW</span>
      {:else}
        <span class="count tnum">{fmt(app.shows.length)}</span>
      {/if}
    </button>
  </div>
  {#if onDevicePage}
    <div class="group">
      <div class="caps head">Devices</div>
      {#each app.devices as d (d.device_id)}
        {@const on = nav.route.name === "device" && (nav.route.id ?? app.active?.device_id) === d.device_id && !nav.pairing}
        <button data-row class="item" class:on aria-current={on ? "page" : undefined} onclick={() => nav.replace({ name: "device", id: d.device_id })}>
          <span class="dot" class:online={d.online} aria-hidden="true"></span>
          <span class="label ellipsis">{d.name}</span>
          {#if app.syncs[d.device_id]?.running}
            <span class="tag tnum">{Math.round(app.syncs[d.device_id].fraction * 100)}%</span>
          {:else if app.syncs[d.device_id]?.phase === "paused"}
            <span class="tag">paused</span>
          {/if}
          <span class="sr-only">{d.online ? "online" : "offline"}</span>
        </button>
      {/each}
      <button data-row class="item pair" class:on={nav.pairing || !app.devices.length} onclick={() => (nav.pairing = true)}>+ Pair a Q2…</button>
    </div>
  {:else}
    <DeviceCard />
  {/if}
  <div class="about small tnum" title="The link protocol versions this app speaks">
    Q2-Tether {version} · protocol {PROTOCOLS}
  </div>
</nav>

<style>
  .about {
    margin-top: auto;
    padding: 12px 10px 4px;
    color: var(--muted, #8a8a8a);
    opacity: 0.7;
  }
  .side {
    width: 232px;
    flex: none;
    background: var(--raised);
    border-right: 1px solid var(--line);
    padding: 14px 10px;
    display: flex;
    flex-direction: column;
    gap: 18px;
    overflow: auto;
  }
  .group {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .head {
    padding: 0 10px 6px;
  }
  .item {
    display: flex;
    align-items: center;
    gap: 10px;
    height: 32px;
    padding: 0 10px;
    border-radius: 8px;
    color: var(--text);
    text-align: left;
    width: 100%;
  }
  .item:hover {
    background: #222225;
  }
  .item.on {
    background: var(--line);
  }
  .glyph {
    width: 20px;
    height: 20px;
    border-radius: 6px;
    display: grid;
    place-items: center;
    color: #fff;
    font-size: 11px;
    font-weight: 700;
    flex: none;
  }
  .label {
    flex: 1;
    min-width: 0;
  }
  .count {
    color: var(--text-3);
  }
  .new {
    height: 18px;
    padding: 0 6px;
    border-radius: 5px;
    background: var(--accent);
    color: var(--accent-ink);
    font-size: 11px;
    font-weight: 700;
    line-height: 18px;
  }
  .dot {
    width: 7px;
    height: 7px;
    border-radius: 4px;
    background: var(--text-3);
    flex: none;
  }
  .dot.online {
    background: var(--green);
  }
  .tag {
    color: var(--accent);
    font-size: 12px;
  }
  .pair {
    color: var(--text-2);
  }
</style>
