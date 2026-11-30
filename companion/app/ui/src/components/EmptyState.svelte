<script lang="ts">
  import type { Snippet } from "svelte";

  let { title, text, children }: { title: string; text?: string; children?: Snippet } = $props();
</script>

<div class="empty" role="status">
  <h2>{title}</h2>
  {#if text}<p>{text}</p>{/if}
  {#if children}<div class="actions">{@render children()}</div>{/if}
</div>

<style>
  .empty {
    margin: 60px auto;
    max-width: 440px;
    text-align: center;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
  }
  h2 {
    font-size: 18px;
    font-weight: 700;
  }
  p {
    margin: 0;
    color: var(--text-2);
    line-height: 1.45;
  }
  .actions {
    margin-top: 12px;
    display: flex;
    gap: 10px;
  }
</style>
