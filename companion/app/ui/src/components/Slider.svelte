<script lang="ts">
  // A thin seek/volume slider over a native range input (keyboard and screen readers work as usual).
  let { label, value, max, step = 1, disabled = false, light = true, big = false, valuetext, onchange }: {
    label: string;
    value: number;
    max: number;
    step?: number;
    disabled?: boolean;
    /** The fill: white for position, grey for volume. */
    light?: boolean;
    big?: boolean;
    valuetext?: string;
    onchange: (v: number) => void;
  } = $props();

  let dragging = $state<number | null>(null);
  const shown = $derived(dragging ?? value);
  const pct = $derived(max > 0 ? Math.min(100, Math.max(0, (shown / max) * 100)) : 0);
</script>

<input
  type="range"
  class:big
  min="0"
  {max}
  {step}
  value={shown}
  {disabled}
  aria-label={label}
  aria-valuetext={valuetext}
  style:--pct="{pct}%"
  style:--fill={light ? "var(--text)" : "var(--text-2)"}
  oninput={(e) => (dragging = Number((e.currentTarget as HTMLInputElement).value))}
  onchange={(e) => {
    onchange(Number((e.currentTarget as HTMLInputElement).value));
    dragging = null;
  }}
/>

<style>
  input {
    -webkit-appearance: none;
    appearance: none;
    flex: 1;
    min-width: 0;
    width: 100%;
    height: 14px;
    margin: 0;
    background: transparent;
    cursor: pointer;
  }
  input:disabled {
    cursor: default;
    opacity: 0.6;
  }
  input::-webkit-slider-runnable-track {
    height: 4px;
    border-radius: 2px;
    background: linear-gradient(to right, var(--fill) 0 var(--pct), var(--fill-2) var(--pct) 100%);
  }
  .big::-webkit-slider-runnable-track {
    height: 6px;
    border-radius: 3px;
  }
  input::-webkit-slider-thumb {
    -webkit-appearance: none;
    width: 12px;
    height: 12px;
    margin-top: -4px;
    border-radius: 6px;
    background: var(--text);
    opacity: 0;
    transition: opacity 0.12s;
  }
  .big::-webkit-slider-thumb {
    width: 14px;
    height: 14px;
    margin-top: -4px;
    border-radius: 7px;
    opacity: 1;
  }
  input:hover:not(:disabled)::-webkit-slider-thumb,
  input:focus-visible::-webkit-slider-thumb {
    opacity: 1;
  }
  input:focus-visible {
    box-shadow: none;
  }
  input:focus-visible::-webkit-slider-runnable-track {
    box-shadow: 0 0 0 2px var(--accent);
  }
</style>
