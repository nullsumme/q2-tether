<script lang="ts" module>
  export type MenuItem = { label: string; run: () => void; danger?: boolean; disabled?: boolean } | "separator";
</script>

<script lang="ts">
  // A small pop-up menu under a "•••" button: arrows move, Enter picks, Escape or a click outside closes.
  import { tick } from "svelte";

  let { items, label }: { items: MenuItem[]; label: string } = $props();

  let open = $state(false);
  let root: HTMLElement | undefined = $state();
  let up = $state(false);

  async function show() {
    open = true;
    await tick();
    const r = root?.getBoundingClientRect();
    up = !!r && r.bottom + 260 > window.innerHeight;
    root?.querySelector<HTMLElement>("[role=menuitem]:not([disabled])")?.focus();
  }

  function close(refocus = true) {
    open = false;
    if (refocus) root?.querySelector<HTMLElement>(".trigger")?.focus();
  }

  function keys(e: KeyboardEvent) {
    if (!open) return;
    const els = [...(root?.querySelectorAll<HTMLElement>("[role=menuitem]:not([disabled])") ?? [])];
    const i = els.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      e.stopPropagation();
      const n = (i + (e.key === "ArrowDown" ? 1 : -1) + els.length) % els.length;
      els[n]?.focus();
    } else if (e.key === "Tab") {
      close(false);
    }
  }

  function outside(e: MouseEvent) {
    if (open && root && !root.contains(e.target as Node)) close(false);
  }
</script>

<svelte:window onmousedown={outside} />

<span class="menu" bind:this={root} onkeydown={keys} role="presentation">
  <button class="trigger" aria-label={label} aria-haspopup="menu" aria-expanded={open} onclick={(e) => (e.stopPropagation(), open ? close() : show())}
    >•••</button
  >
  {#if open}
    <div class="pop" class:up role="menu" aria-label={label}>
      {#each items as it, i (i)}
        {#if it === "separator"}
          <div class="sep" role="separator"></div>
        {:else}
          <button
            role="menuitem"
            class:danger={it.danger}
            disabled={it.disabled}
            onclick={(e) => {
              e.stopPropagation();
              close();
              it.run();
            }}>{it.label}</button
          >
        {/if}
      {/each}
    </div>
  {/if}
</span>

<style>
  .menu {
    position: relative;
    display: inline-flex;
  }
  .trigger {
    width: 28px;
    height: 24px;
    border-radius: 6px;
    color: var(--text-3);
    font-size: 9px;
    letter-spacing: 1px;
  }
  .trigger:hover,
  .trigger[aria-expanded="true"] {
    background: var(--fill-2);
    color: var(--text);
  }
  .pop {
    position: absolute;
    right: 0;
    top: calc(100% + 4px);
    z-index: 30;
    min-width: 200px;
    max-height: 260px;
    overflow: auto;
    padding: 5px;
    border-radius: 10px;
    background: var(--sheet);
    box-shadow:
      0 0 0 1px var(--line),
      0 16px 40px -8px rgba(0, 0, 0, 0.8);
    display: flex;
    flex-direction: column;
  }
  .pop.up {
    top: auto;
    bottom: calc(100% + 4px);
  }
  [role="menuitem"] {
    height: 28px;
    padding: 0 10px;
    border-radius: 6px;
    text-align: left;
    white-space: nowrap;
  }
  [role="menuitem"]:hover:not(:disabled),
  [role="menuitem"]:focus-visible {
    background: var(--accent);
    color: var(--accent-ink);
    box-shadow: none;
  }
  [role="menuitem"]:disabled {
    color: var(--text-3);
  }
  .danger {
    color: var(--red);
  }
  .sep {
    height: 1px;
    margin: 4px 6px;
    background: var(--line);
  }
</style>
