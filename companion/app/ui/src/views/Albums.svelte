<script lang="ts">
  import { app } from "../lib/app.svelte";
  import { nav } from "../lib/nav.svelte";
  import { plural } from "../lib/format";
  import type { AlbumView } from "../lib/types";
  import AlbumGrid from "../components/AlbumGrid.svelte";
  import EmptyState from "../components/EmptyState.svelte";
  import Page from "../components/Page.svelte";
  import ProgressBar from "../components/ProgressBar.svelte";
  import SearchField from "../components/SearchField.svelte";
  import Segmented from "../components/Segmented.svelte";

  type Filter = "all" | "on" | "off";
  type Sort = "artist" | "title" | "year";
  let filter = $state<Filter>("all");
  let sort = $state<Sort>("artist");

  const onPocket = (a: AlbumView) => a.on_device !== "off" || a.on_q2 > 0;
  const shown = $derived.by(() => {
    const q = app.query.trim().toLowerCase();
    let list = app.albums.filter(
      (a) =>
        (filter === "all" || (filter === "on") === onPocket(a)) &&
        (!q || a.title.toLowerCase().includes(q) || a.artist.toLowerCase().includes(q)),
    );
    if (sort === "title") list = [...list].sort((a, b) => a.title.localeCompare(b.title));
    if (sort === "year") list = [...list].sort((a, b) => (b.year ?? 0) - (a.year ?? 0) || a.title.localeCompare(b.title));
    return list;
  });
</script>

<Page title="Albums">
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

  <div class="head">
    <h1>Albums</h1>
    <span class="muted">{plural(app.albums.length, "album")} · {app.albumsOnPocket} on {app.deviceName}</span>
    <label class="sort muted">
      Sort:
      <select bind:value={sort} aria-label="Sort albums">
        <option value="artist">Artist</option>
        <option value="title">Title</option>
        <option value="year">Newest</option>
      </select>
      <span aria-hidden="true">▾</span>
    </label>
  </div>

  {#if app.scan && !app.albums.length}
    <div class="scanning" role="status">
      <span>Reading your music… {app.scan.done.toLocaleString("en-US")} of {app.scan.total.toLocaleString("en-US")}</span>
      <ProgressBar value={app.scan.total ? app.scan.done / app.scan.total : 0} width="320px" />
    </div>
  {:else if !app.albums.length}
    <EmptyState title="No music yet" text="Q2-Tether found no songs in your folders. Add a folder with music, or check the ones you added.">
      <button class="btn btn-primary" onclick={() => void app.addFolder()}>Add folder…</button>
      <button class="btn btn-outline" onclick={() => nav.go({ name: "folders" })}>Folders</button>
    </EmptyState>
  {:else if !shown.length}
    <EmptyState
      title="Nothing here"
      text={app.query ? `No album matches “${app.query}”.` : filter === "on" ? `No album is on ${app.deviceName} yet. Open one and switch it on.` : `Every album is on ${app.deviceName}.`}
    />
  {:else}
    <AlbumGrid albums={shown} onopen={(a) => nav.go({ name: "album", id: a.id })} />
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
  .sort {
    margin-left: auto;
    display: flex;
    gap: 4px;
    align-items: baseline;
  }
  .sort select {
    color: var(--text-2);
    padding: 0;
  }
  .sort:focus-within {
    color: var(--text);
  }
  .scanning {
    display: flex;
    flex-direction: column;
    gap: 10px;
    color: var(--text-2);
    margin-top: 40px;
    align-items: center;
  }
</style>
