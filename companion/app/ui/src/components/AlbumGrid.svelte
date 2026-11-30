<script lang="ts">
  // Album covers in a grid with their ON Q2 / + ADDING / 5 / 11 / LEAVING badges; arrows move between them, Enter
  // opens one.
  import { app } from "../lib/app.svelte";
  import { albumBadge } from "../lib/badges";
  import { gridKeys } from "../lib/keys";
  import type { AlbumView } from "../lib/types";
  import Badge from "./Badge.svelte";
  import Cover from "./Cover.svelte";

  let { albums, min = 150, meta, onopen }: {
    albums: AlbumView[];
    /** Smallest tile width. */
    min?: number;
    /** The second line; the artist by default. */
    meta?: (a: AlbumView) => string;
    onopen: (a: AlbumView) => void;
  } = $props();

  let focused = $state(0);
  const hasDevice = $derived(app.devices.length > 0);
</script>

<div class="grid" style:--min="{min}px" use:gridKeys role="list">
  {#each albums as a, i (a.id)}
    {@const badge = albumBadge(a, hasDevice)}
    <div role="listitem" class="cell">
      <button
        data-cell
        class="tile"
        tabindex={i === focused ? 0 : -1}
        onfocus={() => (focused = i)}
        onclick={() => onopen(a)}
        aria-label="{a.title} by {a.artist}{badge ? ` · ${badge.title}` : ''}"
      >
        <span class="art">
          <Cover art={a.art} title={a.title + a.artist} />
          {#if badge}<span class="badge"><Badge text={badge.text} variant={badge.variant} title={badge.title} size="large" /></span>{/if}
        </span>
        <span class="t ellipsis">{a.title}</span>
        <span class="a ellipsis">{meta ? meta(a) : a.artist}</span>
      </button>
    </div>
  {/each}
</div>

<style>
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(var(--min), 1fr));
    gap: 24px 20px;
  }
  .cell {
    min-width: 0;
  }
  .tile {
    display: flex;
    flex-direction: column;
    gap: 0;
    width: 100%;
    text-align: left;
    color: var(--text);
    border-radius: 10px;
  }
  .tile:focus-visible {
    border-radius: 10px;
  }
  .art {
    position: relative;
    aspect-ratio: 1;
    width: 100%;
    border-radius: 8px;
    overflow: hidden;
    margin-bottom: 8px;
    display: block;
    transition: filter 0.12s;
  }
  .tile:hover .art {
    filter: brightness(1.12);
  }
  .badge {
    position: absolute;
    left: 8px;
    top: 8px;
    display: flex;
  }
  .t {
    font-weight: 600;
    display: block;
    width: 100%;
  }
  .a {
    color: var(--text-2);
    display: block;
    width: 100%;
  }
</style>
