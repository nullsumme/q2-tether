<script lang="ts">
  import { app } from "../lib/app.svelte";
</script>

<div class="wrap" aria-live="polite">
  {#if app.toast}
    <div class="toast" class:error={app.toast.error} role={app.toast.error ? "alert" : "status"}>
      <span>{app.toast.text}</span>
      {#if app.toast.action}
        {@const a = app.toast.action}
        <button class="btn btn-primary btn-small act" onclick={a.run}>{a.label}</button>
      {/if}
      <button aria-label="Dismiss" onclick={() => (app.toast = null)}>×</button>
    </div>
  {/if}
</div>

<style>
  .wrap {
    position: fixed;
    left: 50%;
    bottom: 92px;
    transform: translateX(-50%);
    z-index: 50;
    pointer-events: none;
  }
  .toast {
    pointer-events: auto;
    display: flex;
    align-items: center;
    gap: 12px;
    max-width: 640px;
    padding: 10px 10px 10px 16px;
    border-radius: 12px;
    background: var(--sheet);
    box-shadow:
      0 0 0 1px var(--line),
      0 20px 50px -10px rgba(0, 0, 0, 0.8);
  }
  .toast.error {
    background: #2a1514;
    box-shadow:
      0 0 0 1px rgba(255, 107, 97, 0.45),
      0 20px 50px -10px rgba(0, 0, 0, 0.8);
  }
  .act {
    width: auto;
    height: 28px;
    color: var(--accent-ink);
    font-size: inherit;
  }
  button:not(.act) {
    width: 24px;
    height: 24px;
    border-radius: 6px;
    color: var(--text-2);
    font-size: 16px;
  }
</style>
