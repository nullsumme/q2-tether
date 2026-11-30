<script lang="ts" generics="V extends string">
  let { options, value, label, onchange }: {
    options: { value: V; label: string }[];
    value: V;
    label: string;
    onchange: (v: V) => void;
  } = $props();

  function keys(e: KeyboardEvent) {
    const i = options.findIndex((o) => o.value === value);
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const n = options[(i + d + options.length) % options.length];
    onchange(n.value);
    const host = e.currentTarget as HTMLElement;
    queueMicrotask(() => host.querySelector<HTMLElement>('[aria-checked="true"]')?.focus());
  }
</script>

<div class="seg" role="radiogroup" aria-label={label} tabindex="-1" onkeydown={keys}>
  {#each options as o (o.value)}
    <button
      role="radio"
      aria-checked={o.value === value}
      tabindex={o.value === value ? 0 : -1}
      class:on={o.value === value}
      onclick={() => onchange(o.value)}>{o.label}</button
    >
  {/each}
</div>

<style>
  .seg {
    display: flex;
    padding: 2px;
    gap: 2px;
    border-radius: 8px;
    background: var(--fill);
  }
  button {
    height: 26px;
    padding: 0 12px;
    border-radius: 6px;
    color: var(--text-2);
  }
  button:hover {
    color: var(--text);
  }
  button.on {
    background: var(--fill-3);
    font-weight: 600;
    color: var(--text);
  }
  button:focus-visible {
    border-radius: 6px;
  }
</style>
