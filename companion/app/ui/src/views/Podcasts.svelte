<script lang="ts">
  import { api, errorText } from "../lib/api";
  import { app, isNew } from "../lib/app.svelte";
  import { episodeTag } from "../lib/badges";
  import { ago, bytes, minutes, plural, published } from "../lib/format";
  import { listKeys } from "../lib/keys";
  import { nav } from "../lib/nav.svelte";
  import { now } from "../lib/nowplaying.svelte";
  import { episode as playable } from "../lib/player";
  import { deviceChoices, deviceValue, episodeTitle, frequency, localChoices, playedChoices, withDevice } from "../lib/podcasts";
  import type { EpisodeView, Rules, Show } from "../lib/types";
  import Badge from "../components/Badge.svelte";
  import Cover from "../components/Cover.svelte";
  import EmptyState from "../components/EmptyState.svelte";
  import Menu, { type MenuItem } from "../components/Menu.svelte";
  import Page from "../components/Page.svelte";
  import ProgressBar from "../components/ProgressBar.svelte";
  import Spinner from "../components/Spinner.svelte";

  let { id }: { id?: number } = $props();

  let feed = $state("");
  let adding = $state(false);
  let refreshing = $state(false);

  const show = $derived<Show | null>(app.shows.find((s) => s.id === id) ?? app.shows[0] ?? null);
  const eps = $derived<EpisodeView[] | null>(show ? (app.episodes[show.id] ?? null) : null);
  const name = $derived(app.deviceName);

  const onPocket = (s: Show) => (app.episodes[s.id] ?? []).filter((e) => e.device === "on" || e.device === "adding").length;
  const newCount = (s: Show) => (app.episodes[s.id] ?? []).filter((e) => isNew(e)).length;
  function showSub(s: Show): string {
    const n = onPocket(s);
    const f = frequency(app.episodes[s.id] ?? []);
    return [n ? `${n} on ${name}` : `Not on ${name}`, f].filter(Boolean).join(" · ");
  }

  async function subscribe(e: SubmitEvent) {
    e.preventDefault();
    const url = feed.trim();
    if (!url || adding) return;
    adding = true;
    try {
      const s = await api.subscribe(url);
      feed = "";
      await app.loadPodcasts();
      nav.replace({ name: "podcasts", id: s.id });
      app.schedulePlan();
    } catch (err) {
      app.say("Couldn't subscribe: " + errorText(err), true);
    } finally {
      adding = false;
    }
  }

  async function refresh() {
    refreshing = true;
    const r = await app.run(api.refreshPodcasts(), "Couldn't refresh the feeds");
    refreshing = false;
    if (!r) return;
    await app.loadPodcasts();
    app.schedulePlan();
    const failed = r.failed.length + r.housekeeping.failed.length;
    app.say(
      (r.new_episodes ? `${plural(r.new_episodes, "new episode")}` : "No new episodes") + (failed ? ` · ${failed} failed` : ""),
      failed > 0,
    );
  }

  async function setRules(r: Rules) {
    if (!show) return;
    if ((await app.run(api.setRules(show.id, r), "Couldn't change the rules")) === undefined) return;
    await app.reloadShow(show.id);
    app.schedulePlan();
  }

  async function unsubscribe() {
    if (!show) return;
    const ok = await app.confirm(
      `Unsubscribe from “${show.title}”?`,
      `Its downloads on this computer are deleted; what is on ${name} leaves at the next sync.`,
      "Unsubscribe",
    );
    if (!ok) return;
    if ((await app.run(api.unsubscribe(show.id), "Couldn't unsubscribe")) === undefined) return;
    await app.loadPodcasts();
    nav.replace({ name: "podcasts" });
    app.schedulePlan();
  }

  async function act(e: EpisodeView, p: Promise<unknown>, what: string) {
    if ((await app.run(p, what)) === undefined) return;
    await app.reloadShow(e.show_id);
    app.schedulePlan();
  }

  function download(e: EpisodeView) {
    void act(e, api.download(e.id), "Couldn't download the episode").then(() => {
      const { [e.id]: _, ...rest } = app.downloads;
      app.downloads = rest;
    });
  }

  function menu(e: EpisodeView): MenuItem[] {
    return [
      { label: e.local_path ? "Play" : "Play (download it first)", disabled: !now.available || !e.local_path, run: () => void now.playEpisode(e, show?.title ?? null) },
      e.local_path
        ? { label: "Delete the download", run: () => void act(e, api.deleteDownload(e.id), "Couldn't delete the download") }
        : { label: "Download", disabled: e.id in app.downloads, run: () => download(e) },
      e.played
        ? { label: "Mark as unplayed", run: () => void act(e, api.setPlayed(e.id, false), "Couldn't change it") }
        : { label: "Mark as played", run: () => void act(e, api.setPlayed(e.id, true), "Couldn't change it") },
    ];
  }

  function sub(e: EpisodeView): string {
    const when = published(e.published);
    let len = "";
    if (e.duration_s && e.position && !e.played) len = `${minutes(Math.max(0, e.duration_s - e.position))} left`;
    else if (e.duration_s) len = minutes(e.duration_s);
    const dl = app.downloads[e.id];
    const local = dl ? `downloading ${dl.total ? Math.round((dl.done / dl.total) * 100) + "%" : bytes(dl.done)}` : e.local_path ? "downloaded" : "";
    return [when, len, local].filter(Boolean).join(" · ");
  }
</script>

<Page title="Podcasts">
  {#snippet right()}
    <form class="add" onsubmit={subscribe}>
      <span aria-hidden="true" class="plus">{#if adding}<Spinner size={12} label="Subscribing" />{:else}+{/if}</span>
      <input type="url" placeholder="Paste a podcast feed address" aria-label="Add a podcast by its feed address" bind:value={feed} disabled={adding} />
    </form>
  {/snippet}
  {#snippet columns()}
    <section class="list" aria-label="Shows" use:listKeys>
      {#each app.shows as s (s.id)}
        {@const n = newCount(s)}
        <button data-row class="row" class:on={show?.id === s.id} aria-pressed={show?.id === s.id} onclick={() => nav.replace({ name: "podcasts", id: s.id })}>
          <span class="tile"><Cover art={null} title={s.title} radius={6} /></span>
          <span class="text">
            <span class="name ellipsis">{s.title}</span>
            <span class="sub">{showSub(s)}</span>
          </span>
          {#if n}<Badge text="{n} NEW" variant="accent" />{/if}
        </button>
      {:else}
        <p class="none">No shows yet. Paste a feed address above to subscribe.</p>
      {/each}
    </section>
  {/snippet}

  {#if !show}
    <EmptyState title="No podcasts yet" text="Paste a show's feed address in the field at the top. Q2-Tether checks it every few hours and puts the episodes you choose on the Q2." />
  {:else}
    <div class="head">
      <span class="art"><Cover art={null} title={show.title} radius={10} /></span>
      <div class="info">
        <h1>{show.title}</h1>
        <div class="muted">
          {[show.author, frequency(eps ?? []), plural(show.episodes, "episode") + " in the feed"].filter(Boolean).join(" · ")}
        </div>
        <div class="chips">
          <span class="chip">Subscribed ✓</span>
          <span class="chip muted">Checked {ago(show.last_checked)}</span>
          <button class="chip btn-chip" disabled={refreshing} onclick={() => void refresh()}>{refreshing ? "Checking…" : "Check now"}</button>
          <Menu label="More for {show.title}" items={[{ label: "Unsubscribe", danger: true, run: () => void unsubscribe() }]} />
        </div>
      </div>
    </div>

    <div class="rules">
      <label class="rule">
        <span class="caps">On {name}</span>
        <select value={deviceValue(show.rules)} onchange={(e) => void setRules(withDevice(show!.rules, e.currentTarget.value))}>
          {#each deviceChoices(show.rules) as c (c.value)}<option value={c.value}>{c.label}</option>{/each}
        </select>
      </label>
      <label class="rule">
        <span class="caps">When played on {name}</span>
        <select value={show.rules.played} onchange={(e) => void setRules({ ...show!.rules, played: e.currentTarget.value as Rules["played"] })}>
          {#each playedChoices as c (c.value)}<option value={c.value}>{c.label}</option>{/each}
        </select>
      </label>
      <label class="rule">
        <span class="caps">On this computer</span>
        <select value={show.rules.local} onchange={(e) => void setRules({ ...show!.rules, local: e.currentTarget.value as Rules["local"] })}>
          {#each localChoices(show.rules) as c (c.value)}<option value={c.value}>{c.label}</option>{/each}
        </select>
      </label>
    </div>

    {#if !eps}
      <div class="loading"><Spinner label="Loading episodes" /></div>
    {:else if !eps.length}
      <EmptyState title="No episodes" text="The feed has no episodes yet." />
    {:else}
      <ul class="eps" aria-label="Episodes" use:listKeys>
        {#each eps as e (e.id)}
          {@const fresh = isNew(e)}
          {@const tag = episodeTag(e, fresh, name)}
          {@const started = !!e.position && !e.played && !!e.duration_s}
          {@const playing = now.isCurrent(playable(e.id))}
          <li class="ep" data-row tabindex="-1" ondblclick={() => e.local_path && now.playEpisode(e, show!.title)}>
            <span class="dot" class:new={fresh} class:part={started && !fresh} aria-hidden="true"></span>
            <span class="body">
              <span class="t ellipsis" class:dim={e.played} class:playing>{episodeTitle(e)}</span>
              <span class="s">{sub(e)}</span>
              {#if started}
                <ProgressBar value={e.position! / e.duration_s!} height={3} width="240px" />
              {/if}
              {#if app.downloads[e.id]?.total}
                <ProgressBar value={app.downloads[e.id].done / app.downloads[e.id].total!} height={3} width="240px" color="var(--text-2)" label="Downloading" />
              {/if}
            </span>
            {#if tag}<Badge text={tag.text} variant={tag.variant} title={tag.title} />{/if}
            <span class="more"><Menu label="More for {e.title}" items={menu(e)} /></span>
          </li>
        {/each}
      </ul>
    {/if}
  {/if}
</Page>

<style>
  .add {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 360px;
    height: 30px;
    padding: 0 10px;
    border-radius: 8px;
    background: var(--fill);
    color: var(--text-3);
  }
  .add:focus-within {
    box-shadow: 0 0 0 2px var(--accent);
  }
  .plus {
    color: var(--accent);
    font-weight: 700;
    display: flex;
  }
  .add input {
    flex: 1;
    min-width: 0;
    border: 0;
    background: transparent;
    color: var(--text);
    outline: none;
  }
  .add input::placeholder {
    color: var(--text-3);
  }
  .list {
    width: 320px;
    flex: none;
    border-right: 1px solid var(--line);
    overflow: auto;
    padding: 12px 8px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    padding: 8px 10px;
    border-radius: 10px;
    text-align: left;
  }
  .row:hover {
    background: #1d1d20;
  }
  .row.on {
    background: var(--fill);
  }
  .tile {
    width: 48px;
    height: 48px;
    flex: none;
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .name {
    font-weight: 600;
  }
  .sub {
    color: var(--text-2);
    font-size: 12px;
    margin-top: 2px;
  }
  .none {
    margin: 8px 10px;
    color: var(--text-3);
    font-size: 12px;
    line-height: 1.4;
  }
  .head {
    display: flex;
    gap: 20px;
    align-items: flex-start;
    flex-wrap: wrap;
    margin-bottom: 20px;
  }
  .art {
    width: 132px;
    height: 132px;
    flex: none;
  }
  .info {
    flex: 1;
    min-width: 280px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  h1 {
    font-size: 26px;
    font-weight: 700;
  }
  .chips {
    display: flex;
    gap: 8px;
    margin-top: 12px;
    flex-wrap: wrap;
    align-items: center;
  }
  .chip {
    height: 28px;
    padding: 0 12px;
    border-radius: 14px;
    background: var(--fill);
    line-height: 28px;
  }
  .btn-chip {
    border: 1px solid var(--fill-3);
    background: transparent;
    line-height: 26px;
  }
  .btn-chip:hover:not(:disabled) {
    background: var(--fill);
  }
  .btn-chip:focus-visible {
    border-radius: 14px;
  }
  .rules {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
    margin-bottom: 20px;
  }
  .rule {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 12px 14px;
    border-radius: 12px;
    background: var(--raised);
    border: 1px solid var(--line);
    position: relative;
  }
  .rule:focus-within {
    border-color: var(--accent);
  }
  .rule select {
    font-weight: 600;
    font-size: 14px;
    padding-right: 18px;
  }
  .rule::after {
    content: "▾";
    position: absolute;
    right: 14px;
    bottom: 13px;
    color: var(--text-2);
    pointer-events: none;
  }
  .rule select:focus-visible {
    box-shadow: none;
  }
  .eps {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
  }
  .ep {
    display: flex;
    align-items: center;
    gap: 14px;
    min-height: 56px;
    padding: 6px 12px;
    border-bottom: 1px solid var(--card);
  }
  .ep:hover,
  .ep:focus-within {
    background: #131315;
  }
  .ep:focus-visible {
    box-shadow: inset 0 0 0 2px var(--accent);
    border-radius: 8px;
  }
  .more {
    display: flex;
    opacity: 0;
  }
  .ep:hover .more,
  .ep:focus-within .more {
    opacity: 1;
  }
  .dot {
    width: 8px;
    height: 8px;
    flex: none;
    border-radius: 4px;
  }
  .dot.new {
    background: var(--accent);
  }
  .dot.part {
    box-shadow: inset 0 0 0 1.6px var(--accent);
  }
  .body {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .t {
    font-size: 14px;
    font-weight: 600;
  }
  .t.dim {
    font-weight: 400;
    color: var(--text-2);
  }
  .t.playing {
    color: var(--accent);
  }
  .s {
    color: var(--text-2);
    font-size: 12px;
  }
  .loading {
    display: grid;
    place-items: center;
    padding: 40px;
  }
</style>
