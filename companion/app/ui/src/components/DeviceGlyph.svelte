<script lang="ts">
  // The little Q2 drawing: a screen over the wheel (design/companion/Device.html). size: the width.
  let { size = 32, empty = false }: { size?: number; empty?: boolean } = $props();
  const k = $derived(size / 32);
</script>

<span
  class="dev"
  class:empty
  style:width="{size}px"
  style:height="{size * 1.25}px"
  style:border-radius="{6 * k * (size > 40 ? 1.3 : 1)}px"
  aria-hidden="true"
>
  {#if !empty}
    <span class="screen" style:inset="{5 * k * 0.7 + 1.5}px {5 * k * 0.7 + 1.5}px auto" style:height="{size * 0.42}px"></span>
    <span class="wheel" style:width="{size * 0.44}px" style:height="{size * 0.44}px" style:top="{size * 0.66}px"></span>
  {/if}
</span>

<style>
  .dev {
    position: relative;
    flex: none;
    display: block;
    background: var(--fill-3);
  }
  .dev.empty {
    background: var(--fill);
  }
  .screen {
    position: absolute;
    border-radius: 3px;
    background: var(--ground);
  }
  .wheel {
    position: absolute;
    left: 50%;
    transform: translateX(-50%);
    border-radius: 50%;
    background: var(--fill);
  }
</style>
