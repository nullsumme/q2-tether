<script lang="ts">
  import { app } from "../lib/app.svelte";
  import { clock, formatBadge } from "../lib/format";
  import { nav } from "../lib/nav.svelte";
  import { now } from "../lib/nowplaying.svelte";
  import { linkLabel } from "../lib/storage";
  import Cover from "../components/Cover.svelte";
  import Slider from "../components/Slider.svelte";
  import TitleBar from "../components/TitleBar.svelte";

  const it = $derived(now.item);
  const t = $derived(now.track);
  const off = $derived(!now.available);
  const tip = $derived(off ? now.notReady : undefined);
  const duration = $derived(now.state.duration ?? it?.duration ?? null);
  const d = $derived(app.active);
  const kbps = $derived(t?.duration_ms ? Math.round((t.size * 8) / t.duration_ms) : null);
  const fmt = $derived(
    it ? formatBadge({ format: it.format, bit_depth: t?.bit_depth ?? null, sample_rate: now.state.now?.sample_rate ?? t?.sample_rate ?? null }) : "",
  );
  const output = $derived(now.state.output);
  const pocket = $derived.by(() => {
    if (!t || !d) return null;
    if (t.device === "on") return { text: `Also on ${d.name} ✓`, tone: "green" };
    if (t.device === "adding") return { text: `Arrives on ${d.name} at the next sync`, tone: "accent" };
    if (t.device === "removing") return { text: `Leaves ${d.name} at the next sync`, tone: "red" };
    return null;
  });
</script>

<TitleBar title="Now Playing" backLabel="Library" onback={() => (nav.back.length ? nav.goBack() : nav.go({ name: "albums" }))}>
  {#snippet right()}
    {#if now.available && now.outputs.length}
      <label class="output muted">
        <span>Output</span>
        <select value={now.state.device ?? ""} onfocus={() => void now.refreshOutputs()} onchange={(e) => void now.setOutput(e.currentTarget.value || null)}>
          <option value="">System default</option>
          {#each now.outputs as o (o.id)}<option value={o.id}>{o.name}{o.default ? " (default)" : ""}</option>{/each}
        </select>
      </label>
    {/if}
    {#if d}
      <button class="devchip" onclick={() => nav.go({ name: "device", id: d.device_id })}>
        <span class="dot" class:on={d.online} aria-hidden="true"></span>{d.name} · {d.online && d.status ? linkLabel(d.status.link.via) : "offline"}
      </button>
    {/if}
  {/snippet}
</TitleBar>

<div class="body">
  <main class="player">
    <div class="art">
      {#if it}
        <Cover art={it.art} title={(it.album ?? it.artist) + it.artist} radius={14} shadow label="Cover of {it.album ?? it.title}" />
      {:else}
        <span class="blank" aria-hidden="true"></span>
      {/if}
    </div>

    <div class="panel">
      <div class="titles">
        <div class="tt">
          <h1 class="ellipsis">{it?.title ?? "Nothing playing"}</h1>
          {#if t}
            <div class="by">
              <button class="lnk" onclick={() => nav.go({ name: "artists", id: t!.artist_id })}>{t.artist}</button>
              <span class="faint">·</span>
              <button class="lnk muted" onclick={() => nav.go({ name: "album", id: t!.album_id })}>{t.album}</button>
            </div>
            <div class="meta">
              <span class="fmt">{fmt}</span>
              {#if kbps}<span class="faint small">{kbps.toLocaleString("en-US")} kbps · original file{output && now.state.now?.sample_rate && output.rate !== now.state.now.sample_rate ? ` · played at ${output.rate / 1000} kHz` : ""}</span>{/if}
              {#if pocket}<span class="pod {pocket.tone}" title="Where this song is on {d?.name}">{pocket.text}</span>{/if}
            </div>
          {:else if it}
            <div class="by muted">{it.album ? `${it.artist} · ${it.album}` : it.artist}</div>
          {:else}
            <div class="by muted">{off ? now.notReady + "." : "Play an album, a playlist or an episode."}</div>
          {/if}
        </div>
        {#if t}
          <!-- Hearts come from the Q2's journal; there is no command to set one here yet. -->
          <span class="fav" class:on={t.favourite} role="img" aria-label={t.favourite ? "Favourite" : "Not a favourite"} title="Hearts come from {d?.name ?? 'the Q2'}">♥</span>
        {/if}
      </div>

      <div class="progress">
        <Slider big label="Position" value={now.state.position} max={duration ?? 0} disabled={off || !it || !duration} valuetext="{clock(now.state.position)} of {clock(duration)}" onchange={(v) => now.seek(v)} />
        <div class="times tnum"><span>{it ? clock(now.state.position) : "–:––"}</span><span>{it && duration ? "−" + clock(duration - now.state.position) : "–:––"}</span></div>
      </div>

      <div class="transport">
        <div class="side-l">
          <button class="round" class:on={now.state.shuffle} aria-label="Shuffle" aria-pressed={now.state.shuffle} disabled={off} title={tip ?? "Shuffle"} onclick={() => now.setShuffle(!now.state.shuffle)}>⇄</button>
          <button
            class="round"
            class:on={now.state.repeat !== "off"}
            aria-label="Repeat: {now.state.repeat}"
            disabled={off}
            title={tip ?? `Repeat: ${now.state.repeat === "one" ? "this song" : now.state.repeat}`}
            onclick={() => now.cycleRepeat()}>{now.state.repeat === "one" ? "↻¹" : "↻"}</button
          >
        </div>
        <div class="center">
          <button class="skip" aria-label="Previous" disabled={off || !it} title={tip} onclick={() => now.previous()}>⏮</button>
          <button class="play" aria-label={now.playing ? "Pause" : "Play"} disabled={off || (!it && !now.state.queue_len)} title={tip ?? "Play/Pause (Space)"} onclick={() => now.toggle()}>
            {#if now.playing}
              <svg width="20" height="20" viewBox="0 0 12 12" aria-hidden="true"><rect x="2" y="1" width="3" height="10" rx="1" fill="currentColor" /><rect x="7" y="1" width="3" height="10" rx="1" fill="currentColor" /></svg>
            {:else}
              <svg width="20" height="20" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 1.5v9l7.5-4.5z" fill="currentColor" /></svg>
            {/if}
          </button>
          <button class="skip" aria-label="Next" disabled={off || !it} title={tip} onclick={() => now.next()}>⏭</button>
        </div>
        <div class="side-r">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
            ><path d="M4 9v6h4l5 4V5L8 9z"></path><path d="M16.5 8.5a5 5 0 0 1 0 7"></path></svg
          >
          <Slider label="Volume" value={now.state.volume} max={1} step={0.01} light={false} disabled={off} valuetext="{Math.round(now.state.volume * 100)}%" onchange={(v) => now.volume(v)} />
        </div>
      </div>
    </div>
  </main>

  <aside class="queue" aria-label="Up next">
    <div class="qhead">
      <h2>Up next</h2>
      {#if now.source}<span class="muted ellipsis">from {now.source}</span>{/if}
      <button class="clear" disabled={off || !it} title={tip ?? "Stop playing"} onclick={() => now.clear()}>Stop</button>
    </div>
    <div class="qlist">
      {#if it}
        <div class="qrow current">
          <span class="qart"><Cover art={it.art} title={(it.album ?? it.artist) + it.artist} radius={5} /><span class="glyph" aria-hidden="true">{now.playing ? "▶" : "❚❚"}</span></span>
          <span class="qtext"><span class="qt accent ellipsis">{it.title}</span><span class="qs">Playing now</span></span>
          <span class="qlen tnum">{clock(duration)}</span>
        </div>
      {/if}
      {#each now.upNext as q, i (i)}
        {@const qt = now.trackOf(q.item)}
        <button class="qrow" onclick={() => now.jump((now.queue.index ?? -1) + 1 + i)} disabled={off}>
          <span class="qart"><Cover art={q.art} title={(q.album ?? q.artist) + q.artist} radius={5} /></span>
          <span class="qtext">
            <span class="qt ellipsis">{q.title}</span>
            {#if qt?.device === "adding" && d}
              <span class="qs accent ellipsis">{q.artist} · arrives on {d.name} at the next sync</span>
            {:else}
              <span class="qs ellipsis">{q.artist}</span>
            {/if}
          </span>
          <span class="qlen faint tnum">{clock(q.duration)}</span>
        </button>
      {:else}
        <p class="faint empty">{it ? "Nothing after this." : off ? now.notReady + "." : "The queue is empty."}</p>
      {/each}
    </div>
  </aside>
</div>

<style>
  .devchip {
    display: flex;
    align-items: center;
    gap: 8px;
    height: 30px;
    padding: 0 12px;
    border-radius: 15px;
    background: var(--fill);
  }
  .devchip:focus-visible {
    border-radius: 15px;
  }
  .dot {
    width: 7px;
    height: 7px;
    border-radius: 4px;
    background: var(--text-3);
  }
  .dot.on {
    background: var(--green);
  }
  .body {
    flex: 1;
    min-height: 0;
    display: flex;
    background: #0e131b;
  }
  .player {
    flex: 999 1 560px;
    min-width: 0;
    overflow: auto;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 28px;
    padding: 32px 40px;
  }
  .art {
    width: 100%;
    max-width: min(420px, 48vh);
    aspect-ratio: 1;
  }
  .blank {
    display: block;
    width: 100%;
    height: 100%;
    border-radius: 14px;
    background: var(--raised);
  }
  .panel {
    width: 100%;
    max-width: 620px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }
  .titles {
    display: flex;
    align-items: flex-end;
    gap: 16px;
  }
  .tt {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  h1 {
    font-size: 28px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .by {
    font-size: 15px;
    display: flex;
    gap: 6px;
  }
  .lnk:hover {
    color: var(--accent-hover);
  }
  .meta {
    display: flex;
    gap: 8px;
    margin-top: 8px;
    flex-wrap: wrap;
    align-items: center;
  }
  .fmt {
    height: 22px;
    padding: 0 7px;
    border-radius: 5px;
    box-shadow: inset 0 0 0 1px var(--line-2);
    color: var(--text-2);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.05em;
    line-height: 22px;
  }
  .small {
    font-size: 12px;
  }
  .pod {
    height: 22px;
    padding: 0 9px;
    border-radius: 11px;
    font-size: 12px;
    font-weight: 600;
    line-height: 22px;
  }
  .pod.green {
    background: rgba(60, 207, 124, 0.12);
    color: var(--green);
  }
  .pod.accent {
    background: rgba(255, 138, 61, 0.12);
    color: var(--accent);
  }
  .pod.red {
    background: rgba(255, 107, 97, 0.12);
    color: var(--red);
  }
  .fav {
    width: 40px;
    height: 40px;
    flex: none;
    border-radius: 20px;
    border: 1px solid var(--fill-3);
    color: var(--text-3);
    font-size: 17px;
    display: grid;
    place-items: center;
  }
  .fav.on {
    color: var(--accent);
  }
  .progress {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .times {
    display: flex;
    justify-content: space-between;
    color: var(--text-2);
    font-size: 12px;
  }
  .transport {
    display: flex;
    align-items: center;
    gap: 16px;
  }
  .side-l {
    width: 150px;
    display: flex;
    gap: 6px;
  }
  .round {
    width: 36px;
    height: 36px;
    border-radius: 18px;
    color: var(--text-2);
    font-size: 16px;
  }
  .round.on {
    background: rgba(255, 138, 61, 0.12);
    color: var(--accent);
  }
  .output {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
  }
  .output select {
    color: var(--text);
    max-width: 200px;
    height: 30px;
    padding: 0 10px;
    border-radius: 8px;
    background: var(--fill);
  }
  .round:disabled,
  .skip:disabled,
  .play:disabled {
    opacity: 0.4;
  }
  .center {
    flex: 1;
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 22px;
  }
  .skip {
    width: 44px;
    height: 44px;
    border-radius: 22px;
    font-size: 22px;
  }
  .play {
    width: 64px;
    height: 64px;
    border-radius: 32px;
    background: var(--text);
    color: var(--ground);
    display: grid;
    place-items: center;
  }
  .play:focus-visible {
    border-radius: 32px;
  }
  .side-r {
    width: 150px;
    display: flex;
    align-items: center;
    gap: 10px;
    color: var(--text-2);
  }
  .queue {
    flex: 1 1 360px;
    max-width: 400px;
    min-width: 0;
    background: var(--raised);
    border-left: 1px solid var(--line);
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .qhead {
    padding: 18px 18px 10px;
    display: flex;
    align-items: baseline;
    gap: 10px;
  }
  h2 {
    font-size: 17px;
    font-weight: 700;
    flex: none;
  }
  .clear {
    margin-left: auto;
    height: 26px;
    padding: 0 10px;
    border-radius: 7px;
    border: 1px solid var(--fill-3);
    font-size: 12px;
    color: var(--text-2);
    flex: none;
  }
  .clear:disabled {
    opacity: 0.45;
  }
  .qlist {
    padding: 0 8px;
    overflow: auto;
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .qrow {
    display: flex;
    align-items: center;
    gap: 12px;
    height: 48px;
    padding: 0 10px;
    border-radius: 10px;
    text-align: left;
    width: 100%;
    flex: none;
  }
  button.qrow:hover:not(:disabled) {
    background: #1d1d20;
  }
  .qrow.current {
    height: 52px;
    background: var(--fill);
  }
  .qart {
    width: 36px;
    height: 36px;
    flex: none;
    position: relative;
  }
  .glyph {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    font-size: 11px;
    background: rgba(0, 0, 0, 0.45);
    border-radius: 5px;
  }
  .qtext {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .qt.accent {
    color: var(--accent);
    font-weight: 600;
  }
  .qs {
    color: var(--text-2);
    font-size: 12px;
  }
  .qs.accent {
    color: var(--accent);
  }
  .qlen {
    color: var(--text-2);
    font-size: 12px;
  }
  .empty {
    padding: 10px;
    margin: 0;
  }
</style>
