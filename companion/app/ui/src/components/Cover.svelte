<script lang="ts">
  // Album art from a local file (convertFileSrc), else a quiet tile tinted from the title.
  import { artUrl } from "../lib/api";
  import { tint, tintLight } from "../lib/format";

  let { art, title, radius = 8, round = false, shadow = false, label = "" }: {
    art: string | null | undefined;
    title: string;
    radius?: number;
    round?: boolean;
    shadow?: boolean;
    /** Set when the cover is the thing (Now Playing); otherwise it is decoration. */
    label?: string;
  } = $props();

  let failed = $state(false);
  const src = $derived(failed ? null : artUrl(art));
  $effect(() => {
    void art;
    failed = false;
  });
</script>

<span
  class="cover"
  class:shadow
  style:border-radius={round ? "50%" : `${radius}px`}
  style:background={src ? "var(--fill)" : tint(title)}
  role={label ? "img" : undefined}
  aria-label={label || undefined}
  aria-hidden={label ? undefined : "true"}
>
  {#if src}
    <img {src} alt="" draggable="false" onerror={() => (failed = true)} />
  {:else}
    <span class="disc" style:background={tintLight(title)}></span>
  {/if}
</span>

<style>
  .cover {
    position: relative;
    display: block;
    width: 100%;
    height: 100%;
    overflow: hidden;
    flex: none;
  }
  .shadow {
    box-shadow: 0 30px 80px -30px rgba(0, 0, 0, 0.9);
  }
  img {
    display: block;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .disc {
    position: absolute;
    left: 30%;
    top: 30%;
    width: 40%;
    height: 40%;
    border-radius: 50%;
    opacity: 0.55;
  }
</style>
