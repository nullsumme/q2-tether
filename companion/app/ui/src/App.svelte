<script lang="ts">
  // Placeholder screen: proves the Tauri bridge works. The real UI is built on docs/app-api.md.
  import { invoke } from "@tauri-apps/api/core";

  let info = $state<{ version: string; data_dir: string } | null>(null);
  let error = $state("");

  invoke<{ version: string; data_dir: string }>("app_info")
    .then((i) => (info = i))
    .catch((e) => (error = String(e)));
</script>

<main>
  <h1>Tether Companion</h1>
  {#if info}
    <p>Core {info.version} · data in <code>{info.data_dir}</code></p>
  {:else if error}
    <p class="error">{error}</p>
  {:else}
    <p>Starting…</p>
  {/if}
</main>

<style>
  :global(body) {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    background: #f6f6f4;
    color: #1d1d1f;
  }
  @media (prefers-color-scheme: dark) {
    :global(body) {
      background: #1c1c1e;
      color: #f2f2f7;
    }
  }
  main {
    padding: 48px;
  }
  .error {
    color: #d33;
  }
</style>
