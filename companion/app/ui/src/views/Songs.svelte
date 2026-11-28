<script lang="ts">
  import { api, errorText } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import { now } from "../lib/nowplaying.svelte";
  import { plural } from "../lib/format";
  import type { TrackView } from "../lib/types";
  import EmptyState from "../components/EmptyState.svelte";
  import Page from "../components/Page.svelte";
  import SearchField from "../components/SearchField.svelte";
  import Spinner from "../components/Spinner.svelte";
  import TrackTable from "../components/TrackTable.svelte";

  let tracks = $state<TrackView[] | null>(null);
  let error = $state<string | null>(null);
  let timer: ReturnType<typeof setTimeout> | undefined;

  async function load(q: string) {
    try {
      const ts = await api.tracks(q.trim() ? { search: q.trim() } : undefined);
      tracks = ts;
      now.remember(ts);
      error = null;
    } catch (e) {
      error = errorText(e);
    }
  }
  $effect(() => {
    const q = app.query;
    clearTimeout(timer);
    timer = setTimeout(() => void load(q), tracks ? 200 : 0);
    return () => clearTimeout(timer);
  });
</script>

<Page title="Songs">
  {#snippet right()}
    <SearchField bind:value={app.query} />
  {/snippet}
  <div class="head">
    <h1>Songs</h1>
    {#if tracks}<span class="muted">{plural(tracks.length, "song")}{app.query ? ` matching “${app.query}”` : ""}</span>{/if}
  </div>
  {#if error}
    <EmptyState title="Couldn't list the songs" text={error} />
  {:else if !tracks}
    <div class="loading"><Spinner label="Loading songs" /></div>
  {:else if !tracks.length}
    <EmptyState title={app.query ? "No song matches" : "No songs yet"} text={app.query ? "" : "Add a music folder to see your songs here."} />
  {:else}
    <TrackTable
      tracks={tracks}
      numbering="index"
      columns={["no", "title", "artist", "album", "state", "time"]}
      onplay={(i) => now.playTracks(tracks!, i, "Songs")}
      onchanged={() => void load(app.query)}
    />
  {/if}
</Page>

<style>
  .head {
    display: flex;
    align-items: baseline;
    gap: 12px;
    margin-bottom: 18px;
  }
  h1 {
    font-size: 24px;
    font-weight: 700;
  }
  .loading {
    display: grid;
    place-items: center;
    flex: 1;
  }
</style>
