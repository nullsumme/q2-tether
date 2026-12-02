<script lang="ts">
  // The window: the current page over the player bar, the pairing and settings sheets, dialogs and toasts.
  import "./app.css";
  import { onMount } from "svelte";
  import { app } from "./lib/app.svelte";
  import { typing } from "./lib/keys";
  import { nav } from "./lib/nav.svelte";
  import { now } from "./lib/nowplaying.svelte";
  import ConfirmDialog from "./components/ConfirmDialog.svelte";
  import PairSheet from "./components/PairSheet.svelte";
  import PlayerBar from "./components/PlayerBar.svelte";
  import SettingsSheet from "./components/SettingsSheet.svelte";
  import Spinner from "./components/Spinner.svelte";
  import TitleBar from "./components/TitleBar.svelte";
  import Toast from "./components/Toast.svelte";
  import Album from "./views/Album.svelte";
  import Albums from "./views/Albums.svelte";
  import Artists from "./views/Artists.svelte";
  import Device from "./views/Device.svelte";
  import Folders from "./views/Folders.svelte";
  import NowPlaying from "./views/NowPlaying.svelte";
  import Playlists from "./views/Playlists.svelte";
  import Podcasts from "./views/Podcasts.svelte";
  import Songs from "./views/Songs.svelte";
  import Welcome from "./views/Welcome.svelte";

  onMount(() => {
    void app.init();
    void now.init();
  });

  let lastFocus = 0;
  function focused() {
    // Coming back to the window: look at the Q2s again (at most every 20 s).
    if (!app.ready || Date.now() - lastFocus < 20_000) return;
    lastFocus = Date.now();
    void app.lookForDevices();
  }

  function keys(e: KeyboardEvent) {
    if (app.asking) return;
    const mod = e.metaKey || e.ctrlKey;
    if (mod && e.key === "[") {
      e.preventDefault();
      nav.goBack();
    } else if (mod && e.key === "]") {
      e.preventDefault();
      nav.goForward();
    } else if (mod && e.key === "f") {
      const field = document.querySelector<HTMLInputElement>('header input[type="search"], header input[type="url"]');
      if (field) {
        e.preventDefault();
        field.focus();
      }
    } else if (e.key === " " && !mod && !typing(e)) {
      // Space plays and pauses, except on a control the keyboard is on (a clicked button keeps the focus, but
      // not a visible one: Space still plays and pauses then).
      const t = e.target as HTMLElement;
      const control = t.closest("button, a, [role=switch], [role=radio], label");
      if (control && t.matches(":focus-visible") && !t.closest("[data-space-plays], [data-cell]")) return;
      if (!now.available) return;
      e.preventDefault();
      void now.toggle();
    } else if (e.key === "Escape" && nav.pairing) {
      nav.pairing = false;
    } else if (e.key === "Escape" && nav.settings) {
      nav.settings = false;
    } else if (mod && e.key === ",") {
      e.preventDefault();
      nav.settings = true;
    }
  }
</script>

<svelte:window onkeydown={keys} onfocus={focused} />

<div class="window">
  {#if app.fatal}
    <TitleBar title="Q2-Tether" history={false} />
    <div class="center" role="alert">
      <h1>Q2-Tether couldn't start</h1>
      <p class="muted">{app.fatal}</p>
      <button class="btn btn-outline" onclick={() => location.reload()}>Try again</button>
    </div>
  {:else if !app.ready}
    <TitleBar title="Q2-Tether" history={false} />
    <div class="center"><Spinner label="Opening your library" size={22} /></div>
  {:else if nav.route.name === "welcome"}
    <Welcome />
  {:else}
    {@const r = nav.route}
    {#if r.name === "albums"}
      <Albums />
    {:else if r.name === "album"}
      <Album id={r.id} />
    {:else if r.name === "artists"}
      <Artists id={r.id} />
    {:else if r.name === "songs"}
      <Songs />
    {:else if r.name === "playlists"}
      <Playlists id={r.id} />
    {:else if r.name === "folders"}
      <Folders />
    {:else if r.name === "podcasts"}
      <Podcasts id={r.id} />
    {:else if r.name === "device"}
      <Device id={r.id} />
    {:else if r.name === "now"}
      <NowPlaying />
    {/if}
    {#if r.name !== "now"}<PlayerBar />{/if}
  {/if}
</div>

{#if nav.pairing && app.ready}<PairSheet />{/if}
{#if nav.settings && app.ready}<SettingsSheet />{/if}
<ConfirmDialog />
<Toast />

<style>
  .window {
    height: 100%;
    display: flex;
    flex-direction: column;
  }
  .center {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 40px;
    text-align: center;
  }
  h1 {
    font-size: 22px;
    font-weight: 700;
  }
  p {
    margin: 0;
    max-width: 520px;
  }
</style>
