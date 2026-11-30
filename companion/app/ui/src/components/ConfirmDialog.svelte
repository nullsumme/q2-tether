<script lang="ts">
  // The app's confirmation dialog (app.confirm): Escape or Cancel says no.
  import { app } from "../lib/app.svelte";

  let okButton: HTMLButtonElement | undefined = $state();
  $effect(() => {
    if (app.asking) queueMicrotask(() => okButton?.focus());
  });
</script>

{#if app.asking}
  {@const a = app.asking}
  <div class="scrim" role="presentation" onmousedown={(e) => e.target === e.currentTarget && a.resolve(false)}>
    <div class="dialog" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-text" tabindex="-1" onkeydown={(e) => e.key === "Escape" && a.resolve(false)}>
      <h2 id="confirm-title">{a.title}</h2>
      <p id="confirm-text">{a.text}</p>
      <div class="actions">
        <button class="btn btn-outline" onclick={() => a.resolve(false)}>Cancel</button>
        <button class="btn" class:danger={a.danger} class:btn-primary={!a.danger} bind:this={okButton} onclick={() => a.resolve(true)}>{a.ok}</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .scrim {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: rgba(0, 0, 0, 0.62);
    display: grid;
    place-items: center;
  }
  .dialog {
    width: 420px;
    padding: 22px;
    border-radius: 16px;
    background: var(--sheet);
    box-shadow:
      0 0 0 1px var(--line),
      0 30px 80px -20px rgba(0, 0, 0, 0.8);
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  h2 {
    font-size: 16px;
    font-weight: 700;
  }
  p {
    margin: 0;
    color: var(--text-2);
    line-height: 1.45;
  }
  .actions {
    margin-top: 14px;
    display: flex;
    justify-content: flex-end;
    gap: 10px;
  }
  .danger {
    background: var(--red);
    color: var(--red-ink);
    font-weight: 700;
  }
</style>
