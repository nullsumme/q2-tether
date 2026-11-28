<script lang="ts">
  // A page's frame: the title bar, the sidebar and the scrolling content.
  import type { Snippet } from "svelte";
  import Sidebar from "./Sidebar.svelte";
  import TitleBar from "./TitleBar.svelte";

  let { title, backLabel, onback, right, children, columns, padded = true }: {
    title: string;
    backLabel?: string;
    onback?: () => void;
    right?: Snippet;
    children: Snippet;
    /** A list column between the sidebar and the content (artists, shows, playlists). */
    columns?: Snippet;
    padded?: boolean;
  } = $props();
</script>

<TitleBar {title} {backLabel} {onback} {right} />
<div class="body">
  <Sidebar />
  {#if columns}{@render columns()}{/if}
  <main class:padded>
    {@render children()}
  </main>
</div>

<style>
  .body {
    flex: 1;
    min-height: 0;
    display: flex;
  }
  main {
    flex: 999 1 480px;
    min-width: 0;
    overflow: auto;
    display: flex;
    flex-direction: column;
  }
  main.padded {
    padding: 24px 28px;
  }
</style>
