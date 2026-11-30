<script lang="ts">
  let { value, height = 6, color = "var(--accent)", track = "var(--fill-2)", label, width = "100%" }: {
    /** 0 – 1 */
    value: number;
    height?: number;
    color?: string;
    track?: string;
    /** Set to make it a progressbar for assistive tech; leave empty for decoration. */
    label?: string;
    width?: string;
  } = $props();
  const pct = $derived(Math.round(Math.max(0, Math.min(1, value)) * 100));
</script>

<span
  class="track"
  style:height="{height}px"
  style:border-radius="{height / 2}px"
  style:background={track}
  style:width
  role={label ? "progressbar" : undefined}
  aria-label={label}
  aria-valuemin={label ? 0 : undefined}
  aria-valuemax={label ? 100 : undefined}
  aria-valuenow={label ? pct : undefined}
  aria-hidden={label ? undefined : "true"}
>
  <span class="fill" style:width="{pct}%" style:background={color} style:border-radius="{height / 2}px"></span>
</span>

<style>
  .track {
    display: block;
    overflow: hidden;
    flex: none;
    max-width: 100%;
  }
  .fill {
    display: block;
    height: 100%;
    transition: width 0.3s ease;
  }
</style>
