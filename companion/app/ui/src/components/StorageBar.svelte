<script lang="ts">
  // The card's storage as coloured segments over the whole card (design/companion/Device.html).
  import type { Segment } from "../lib/storage";

  let { segments, total, height = 6, gap = 0, label }: {
    segments: Segment[];
    total: number;
    height?: number;
    gap?: number;
    label: string;
  } = $props();

  const pct = (v: number) => (total > 0 ? Math.max(0, Math.min(100, (v / total) * 100)) : 0);
</script>

<div class="bar" style:height="{height}px" style:border-radius="{height / 2}px" style:gap="{gap}px" role="img" aria-label={label}>
  {#each segments as s (s.label)}
    {#if s.value > 0}
      <span
        class:striped={s.striped}
        style:width="{Math.max(pct(s.value), 0.6)}%"
        style:--c={s.color}
        title={s.label}
      ></span>
    {/if}
  {/each}
</div>

<style>
  .bar {
    display: flex;
    overflow: hidden;
    background: var(--fill-2);
  }
  span {
    flex: none;
    background: var(--c);
  }
  .striped {
    background: repeating-linear-gradient(45deg, var(--accent) 0 4px, #c96a2a 4px 8px);
  }
</style>
