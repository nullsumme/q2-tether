<script lang="ts">
  // A playlist's cover: the art of its first four songs in a 2 × 2 grid.
  import Cover from "./Cover.svelte";

  let { arts, title, radius = 6 }: { arts: (string | null)[]; title: string; radius?: number } = $props();
  const four = $derived([0, 1, 2, 3].map((i) => arts[i] ?? arts[0] ?? null));
</script>

<span class="mosaic" style:border-radius="{radius}px" aria-hidden="true">
  {#each four as a, i (i)}
    <span><Cover art={a} title={title + i} radius={0} /></span>
  {/each}
</span>

<style>
  .mosaic {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-rows: repeat(2, minmax(0, 1fr));
    width: 100%;
    height: 100%;
    overflow: hidden;
  }
  span span {
    display: block;
    min-width: 0;
    min-height: 0;
  }
</style>
