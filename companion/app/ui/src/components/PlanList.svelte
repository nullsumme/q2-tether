<script lang="ts">
  // The next sync's plan: + what goes over, − what leaves, one row per album, show or the playlists
  // (design/companion/Device.html).
  import { app } from "../lib/app.svelte";
  import { bytes } from "../lib/format";
  import { planRows } from "../lib/plan";
  import type { Plan } from "../lib/types";
  import Cover from "./Cover.svelte";

  let { plan }: { plan: Plan } = $props();
  const rows = $derived(planRows(plan, app.albums));
</script>

<ul class="plan" aria-label="Next sync">
  {#each rows as r (r.key)}
    <li>
      <span class="sign" class:add={r.add} aria-label={r.add ? "Goes over" : "Leaves"}>{r.add ? "+" : "−"}</span>
      <span class="thumb">
        {#if r.kind === "playlist"}
          <span class="glyph" style:background="#2f86ad" aria-hidden="true">P</span>
        {:else}
          <Cover art={r.art} title={r.title.split(" · ")[0]} radius={5} />
        {/if}
      </span>
      <span class="text">
        <span class="t ellipsis">{r.title}</span>
        <span class="why ellipsis">{r.why}</span>
      </span>
      <span class="size tnum">{r.add ? bytes(r.size) : bytes(-r.size)}</span>
    </li>
  {/each}
</ul>

<style>
  .plan {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
  }
  li {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: 44px;
    padding: 4px 0;
  }
  .sign {
    width: 20px;
    flex: none;
    font-weight: 700;
    font-size: 15px;
    text-align: center;
    color: var(--red);
  }
  .sign.add {
    color: var(--green);
  }
  .thumb {
    width: 32px;
    height: 32px;
    flex: none;
  }
  .glyph {
    width: 100%;
    height: 100%;
    border-radius: 5px;
    display: grid;
    place-items: center;
    color: #fff;
    font-weight: 700;
    font-size: 12px;
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .t {
    font-weight: 600;
  }
  .why {
    color: var(--text-2);
    font-size: 12px;
  }
  .size {
    color: var(--text-2);
    white-space: nowrap;
  }
</style>
