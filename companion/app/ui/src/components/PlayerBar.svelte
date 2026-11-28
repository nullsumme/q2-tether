<script lang="ts">
  // The bottom player bar (docs/mocks/Main.html; Podcasts.html for episodes: −15 / +30).
  import { now } from "../lib/nowplaying.svelte";
  import { nav } from "../lib/nav.svelte";
  import { clock, formatBadge } from "../lib/format";
  import Cover from "./Cover.svelte";
  import Slider from "./Slider.svelte";

  const it = $derived(now.item);
  const off = $derived(!now.available);
  const tip = $derived(off ? now.notReady : undefined);
  const duration = $derived(now.state.duration ?? it?.duration ?? null);
  const isEpisode = $derived(it?.playable.kind === "episode");
</script>

<footer class="bar" aria-label="Player">
  <div class="who">
    <span class="art">
      {#if it}<Cover art={it.art} title={it.sub || it.title} radius={6} />{:else}<span class="blank"></span>{/if}
    </span>
    <div class="text">
      {#if it}
        <div class="title ellipsis">{it.title}</div>
        <div class="sub ellipsis">{it.sub}{isEpisode && duration ? ` · ${clock(duration - now.state.position)} left` : ""}</div>
      {:else}
        <div class="title faint">Nothing playing</div>
        <div class="sub faint ellipsis">{off ? now.notReady : "Pick an album or a song"}</div>
      {/if}
    </div>
  </div>

  <div class="mid">
    <div class="transport">
      {#if isEpisode}
        <button class="side" aria-label="Back 15 seconds" disabled={off} title={tip} onclick={() => now.skip(-15)}>−15</button>
      {:else}
        <!-- TODO(player): shuffle and repeat once the player has them; the queue is shuffled when it starts. -->
        <button class="side" aria-label="Shuffle" disabled title={tip ?? "Shuffle starts from Shuffle on an album or playlist"}>⇄</button>
      {/if}
      <button class="skip" aria-label="Previous" disabled={off || !it} title={tip} onclick={() => now.previous()}>⏮</button>
      <button class="play" aria-label={now.state.playing ? "Pause" : "Play"} disabled={off || !it} title={tip ?? "Play/Pause (Space)"} onclick={() => now.toggle()}>
        {#if now.state.playing}
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><rect x="2" y="1" width="3" height="10" rx="1" fill="currentColor" /><rect x="7" y="1" width="3" height="10" rx="1" fill="currentColor" /></svg>
        {:else}
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 1.5v9l7.5-4.5z" fill="currentColor" /></svg>
        {/if}
      </button>
      <button class="skip" aria-label="Next" disabled={off || !it} title={tip} onclick={() => now.next()}>⏭</button>
      {#if isEpisode}
        <button class="side" aria-label="Forward 30 seconds" disabled={off} title={tip} onclick={() => now.skip(30)}>+30</button>
      {:else}
        <button class="side" aria-label="Repeat" disabled title={tip ?? "Not in the player yet"}>↻</button>
      {/if}
    </div>
    <div class="time tnum">
      <span>{it ? clock(now.state.position) : "–:––"}</span>
      <Slider
        label="Position"
        value={now.state.position}
        max={duration ?? 0}
        disabled={off || !it || !duration}
        valuetext="{clock(now.state.position)} of {clock(duration)}"
        onchange={(v) => now.seek(v)}
      />
      <span>{it && duration ? "−" + clock(duration - now.state.position) : "–:––"}</span>
    </div>
  </div>

  <div class="right">
    <button class="open" aria-label="Open Now Playing" title="Now Playing" onclick={() => nav.go({ name: "now" })}>⤢</button>
    {#if it?.track}
      <span class="fmt">{formatBadge(it.track)}</span>
    {/if}
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
      ><path d="M4 9v6h4l5 4V5L8 9z"></path></svg
    >
    <span class="vol">
      <Slider label="Volume" value={now.state.volume} max={1} step={0.01} disabled={off} light={false} valuetext="{Math.round(now.state.volume * 100)}%" onchange={(v) => now.volume(v)} />
    </span>
  </div>
</footer>

<style>
  .bar {
    height: 76px;
    flex: none;
    display: flex;
    align-items: center;
    gap: 18px;
    padding: 0 18px;
    background: var(--raised);
    border-top: 1px solid var(--line);
  }
  .who {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 280px;
    min-width: 0;
  }
  .art {
    width: 48px;
    height: 48px;
    flex: none;
  }
  .blank {
    display: block;
    width: 100%;
    height: 100%;
    border-radius: 6px;
    background: var(--fill);
  }
  .text {
    min-width: 0;
  }
  .title {
    font-weight: 600;
  }
  .sub {
    color: var(--text-2);
  }
  .mid {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }
  .transport {
    display: flex;
    align-items: center;
    gap: 18px;
  }
  .transport button:disabled {
    opacity: 0.4;
  }
  .side {
    color: var(--text-2);
    min-width: 22px;
    font-size: 12px;
  }
  .skip {
    color: var(--text);
    font-size: 16px;
  }
  .play {
    width: 34px;
    height: 34px;
    border-radius: 17px;
    background: var(--text);
    color: var(--ground);
    display: grid;
    place-items: center;
  }
  .play:focus-visible {
    border-radius: 17px;
  }
  .time {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    max-width: 560px;
    color: var(--text-2);
    font-size: 11px;
  }
  .right {
    width: 280px;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 12px;
    color: var(--text-2);
  }
  .open {
    color: var(--text-2);
    font-size: 15px;
  }
  .open:hover {
    color: var(--text);
  }
  .fmt {
    height: 20px;
    padding: 0 6px;
    border-radius: 4px;
    border: 1px solid var(--line-2);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.05em;
    line-height: 18px;
  }
  .vol {
    width: 90px;
    display: flex;
  }
</style>
