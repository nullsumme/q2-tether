<script lang="ts">
  // The music folders with how far reading them got (design/companion/Welcome.html).
  import { app } from "../lib/app.svelte";
  import { plural, tilde } from "../lib/format";
  import Badge from "./Badge.svelte";

  function state(id: number): { text: string; variant: "green" | "outline-accent" | "outline" } | null {
    const s = app.scan;
    if (s?.queue[0] === id) return { text: "READING", variant: "outline-accent" };
    if (s?.queue.includes(id)) return { text: "NEXT", variant: "outline" };
    const f = app.folders.find((x) => x.id === id);
    return f && f.tracks > 0 ? { text: "READ ✓", variant: "green" } : null;
  }

  async function remove(id: number, path: string) {
    const ok = await app.confirm(
      `Remove ${tilde(path)}?`,
      "Q2-Tether forgets the songs in it; the files stay where they are. What came from it leaves the Q2 at the next sync.",
      "Remove",
    );
    if (ok) await app.removeFolder(id);
  }
</script>

<div class="folders">
  {#each app.folders as f (f.id)}
    {@const st = state(f.id)}
    <div class="row">
      <span class="icon" aria-hidden="true"
        ><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
          ><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path></svg
        ></span
      >
      <span class="text">
        <span class="path ellipsis" title={f.path}>{tilde(f.path)}</span>
        <span class="sub">
          {#if app.scan?.queue[0] === f.id && app.scan.total}
            {app.scan.done.toLocaleString("en-US")} of {plural(app.scan.total, "file")} read
          {:else}
            {plural(f.tracks, "song")}
          {/if}
        </span>
      </span>
      {#if st}<Badge text={st.text} variant={st.variant} size="large" />{/if}
      <button class="x" aria-label="Remove {tilde(f.path)}" title="Remove" onclick={() => void remove(f.id, f.path)}>×</button>
    </div>
  {/each}
  <button class="add" onclick={() => void app.addFolder()}>
    <span class="plus" aria-hidden="true">+</span>Add folder…
  </button>
</div>

<style>
  .folders {
    display: flex;
    flex-direction: column;
    border-radius: 12px;
    background: var(--ground);
    border: 1px solid var(--line);
    overflow: hidden;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: 56px;
    padding: 0 12px 0 14px;
    border-bottom: 1px solid var(--card);
  }
  .icon {
    width: 32px;
    height: 32px;
    flex: none;
    border-radius: 8px;
    background: var(--fill);
    display: grid;
    place-items: center;
    color: var(--text-2);
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .path {
    font-weight: 600;
  }
  .sub {
    color: var(--text-2);
    font-size: 12px;
    margin-top: 2px;
  }
  .x {
    width: 28px;
    height: 28px;
    border-radius: 7px;
    color: var(--text-3);
    font-size: 16px;
  }
  .x:hover {
    background: var(--fill);
    color: var(--text);
  }
  .add {
    height: 48px;
    color: var(--accent);
    font-weight: 600;
    text-align: left;
    padding: 0 14px;
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .add:hover {
    background: var(--accent-soft);
  }
  .add:focus-visible {
    border-radius: 0 0 12px 12px;
  }
  .plus {
    width: 32px;
    height: 32px;
    border-radius: 8px;
    border: 1px dashed var(--line-2);
    display: grid;
    place-items: center;
    font-size: 18px;
    line-height: 1;
  }
</style>
