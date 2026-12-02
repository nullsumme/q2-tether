<script lang="ts">
  // The 52 px window bar: on a Mac the native traffic lights sit on its left (overlay title bar; elsewhere the system's
  // own title bar is above and the spot stays empty), then back/forward and the page title; pages put their own
  // controls on the right. Dragging the bar moves the window.
  import type { Snippet } from "svelte";
  import { nav } from "../lib/nav.svelte";
  import { shortcut } from "../lib/platform";

  let { title, backLabel, onback, history = true, right, steps }: {
    title: string;
    /** "‹ Albums": a parent link instead of the history arrows. */
    backLabel?: string;
    onback?: () => void;
    history?: boolean;
    right?: Snippet;
    steps?: Snippet;
  } = $props();
</script>

<header class="bar" data-tauri-drag-region>
  <span class="lights" data-tauri-drag-region></span>
  <div class="lead" data-tauri-drag-region>
    {#if backLabel && onback}
      <button class="parent" onclick={onback}>‹ {backLabel}</button>
    {:else if history}
      <div class="arrows">
        <button aria-label="Back" title="Back ({shortcut('[')})" disabled={!nav.back.length} onclick={() => nav.goBack()}>‹</button>
        <button aria-label="Forward" title="Forward ({shortcut(']')})" disabled={!nav.forward.length} onclick={() => nav.goForward()}
          >›</button
        >
      </div>
    {/if}
    <h1 class="title ellipsis" data-tauri-drag-region>{title}</h1>
  </div>
  {#if steps}{@render steps()}{/if}
  {#if right}<div class="right">{@render right()}</div>{/if}
</header>

<style>
  .bar {
    height: 52px;
    flex: none;
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 0 16px;
    background: var(--raised);
    border-bottom: 1px solid var(--line);
  }
  .lights {
    width: 52px;
    flex: none;
    align-self: stretch;
  }
  .lead {
    margin-left: 196px;
    display: flex;
    align-items: center;
    gap: 16px;
    min-width: 0;
    flex: 1;
    align-self: stretch;
  }
  .arrows {
    display: flex;
    gap: 6px;
  }
  .arrows button {
    width: 28px;
    height: 28px;
    border-radius: 7px;
    display: grid;
    place-items: center;
    color: var(--text-2);
    font-size: 18px;
    line-height: 1;
  }
  .arrows button:hover:not(:disabled) {
    background: var(--fill);
    color: var(--text);
  }
  .arrows button:disabled {
    color: var(--text-3);
    opacity: 0.6;
  }
  .parent {
    color: var(--text-2);
    white-space: nowrap;
  }
  .parent:hover {
    color: var(--text);
  }
  .title {
    font-size: 15px;
    font-weight: 600;
  }
  .right {
    margin-left: auto;
    display: flex;
    gap: 10px;
    align-items: center;
    flex: none;
  }
</style>
