<script lang="ts">
  import { api, errorText } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import { nav } from "../lib/nav.svelte";
  import { ago, bytes, day, plural } from "../lib/format";
  import { planEmpty } from "../lib/plan";
  import { computer, eject } from "../lib/platform";
  import { cardSegments, freeAfter, linkLabel, storageLabel } from "../lib/storage";
  import type { DeviceView, LogEntry, Plan } from "../lib/types";
  import DeviceGlyph from "../components/DeviceGlyph.svelte";
  import FirmwareSection from "../components/FirmwareSection.svelte";
  import Page from "../components/Page.svelte";
  import PlanList from "../components/PlanList.svelte";
  import Spinner from "../components/Spinner.svelte";
  import StorageBar from "../components/StorageBar.svelte";
  import SyncPanel from "../components/SyncPanel.svelte";

  let { id }: { id?: string } = $props();

  const d = $derived<DeviceView | null>(app.devices.find((x) => x.device_id === id) ?? app.active);
  const hello = $derived(d ? (app.hellos[d.device_id] ?? null) : null);
  const run = $derived(d ? (app.syncs[d.device_id] ?? null) : null);
  const status = $derived(d?.status ?? null);
  const usb = $derived(d ? app.usbFor(d.device_id) : null);
  /** The card is on this computer as a USB drive, not in reach over Wi-Fi: syncs go over USB. */
  const overUsb = $derived(!!usb && (!d?.online || status?.card.present === false));
  const isActive = $derived(!!d && d.device_id === app.active?.device_id);

  // The active Q2's plan lives in the store (the sidebar shows it too); another Q2's is loaded here.
  let ownPlan = $state<Plan | null>(null);
  let ownPlanError = $state<string | null>(null);
  const plan = $derived(isActive ? app.plan : ownPlan);
  const planError = $derived(isActive ? app.planError : ownPlanError);

  let journal = $state<LogEntry[] | null>(null);
  let looking = $state(false);

  async function look() {
    if (!d) return;
    looking = true;
    await app.lookForDevices();
    looking = false;
  }

  // What came from the Q2: again when a quiet background check took its journal.
  $effect(() => {
    const id = d?.device_id;
    if (!id) return;
    void app.journalTicks[id];
    void api
      .journal(id, 50)
      .then((j) => (journal = j))
      .catch(() => (journal = []));
  });

  $effect(() => {
    const dev = d;
    if (!dev) return;
    if (dev.device_id !== app.active?.device_id && dev.online) {
      ownPlan = null;
      api
        .plan({ via: "wifi", device_id: dev.device_id })
        .then((p) => ((ownPlan = p), (ownPlanError = null)))
        .catch((e) => (ownPlanError = errorText(e)));
    } else if (dev.online) {
      app.schedulePlan(0); // a switch flipped just before coming here may not be in the plan yet
    }
  });

  // After a sync the journal has new entries.
  $effect(() => {
    if (run && !run.running && run.report && d) void api.journal(d.device_id, 50).then((j) => (journal = j));
  });

  let renaming = $state(false);
  let nameDraft = $state("");

  function startRename() {
    if (!d) return;
    nameDraft = d.name;
    renaming = true;
  }

  async function saveName() {
    if (!renaming || !d) return;
    renaming = false;
    const name = nameDraft.trim();
    if (name && name !== d.name) await app.rename(d.device_id, name);
  }

  function focusSelect(el: HTMLInputElement) {
    el.focus();
    el.select();
  }

  function syncNow() {
    if (d) void app.startSync(d.device_id, overUsb ? usb!.root : undefined);
  }

  async function forget() {
    if (!d) return;
    const ok = await app.confirm(
      `Forget ${d.name}?`,
      `This computer stops syncing with it${d.online ? " and it forgets this computer too" : ""}. The music on its card stays.`,
      "Forget",
    );
    if (ok) await app.forget(d.device_id);
  }

  function journalLine(e: LogEntry): { icon: string; text: string } {
    const t = e.title ?? e.path.split("/").filter(Boolean).pop() ?? e.path;
    switch (e.event) {
      case "played":
        return { icon: "✓", text: `Played “${t}”` };
      case "position": {
        const s = Number(e.detail ?? 0);
        const m = Math.floor(s / 60);
        return { icon: "◔", text: `Stopped “${t}” at ${m}:${String(Math.floor(s % 60)).padStart(2, "0")}` };
      }
      case "favourite":
        return e.detail === "false" ? { icon: "♡", text: `No longer a favourite: “${t}”` } : { icon: "♥", text: `Favourite: “${t}”` };
      case "remove_request":
        return { icon: "−", text: `Asked to remove “${t}”` };
      case "keep_request":
        return { icon: "+", text: `Asked to keep “${t}”` };
      case "plays":
        return { icon: "▶", text: `${plural(Number(e.detail ?? 1), "play")} of “${t}”` };
    }
  }

  const syncSub = $derived.by(() => {
    if (!plan) return "";
    if (planEmpty(plan)) return "Nothing to send";
    const parts = [`+${bytes(plan.add_bytes)}`];
    if (plan.remove_bytes) parts.push(bytes(-plan.remove_bytes));
    return parts.join(" · ") + (overUsb ? " · over USB" : usb ? " · over Wi-Fi or USB" : " · over Wi-Fi");
  });
</script>

<Page title={nav.pairing && !d ? "Devices" : (d?.name ?? "Devices")}>
  {#if !d}
    <div class="head">
      <DeviceGlyph size={64} empty />
      <div class="who">
        <h1>No Q2 yet</h1>
        <div class="muted sub">Pair one to choose what goes on it. It has to run the Tether firmware and be on this Wi-Fi.</div>
      </div>
      <button class="btn btn-primary big" onclick={() => (nav.pairing = true)}>Pair a Q2…</button>
    </div>
    <div class="skeleton" aria-hidden="true"></div>
    <div class="two" aria-hidden="true"><div class="skeleton tall"></div><div class="skeleton tall"></div></div>
  {:else}
    <div class="head">
      <DeviceGlyph size={64} />
      <div class="who">
        {#if renaming}
          <input
            class="rename"
            aria-label="Name of this Q2"
            maxlength="40"
            bind:value={nameDraft}
            use:focusSelect
            onblur={saveName}
            onkeydown={(e) => {
              if (e.key === "Enter") void saveName();
              else if (e.key === "Escape") renaming = false;
            }}
          />
        {:else}
          <h1><button class="name-btn" title="Rename this Q2 on this computer" onclick={startRename}>{d.name}</button></h1>
        {/if}
        <div class="muted sub">
          {[hello?.model ?? "Shanling Q2", hello ? (/^tether\b/i.test(hello.firmware) ? hello.firmware : `Tether ${hello.firmware}`) : null, status?.card.present ? `${bytes(status.card.total)} card` : null, d.host]
            .filter(Boolean)
            .join(" · ")}
        </div>
        <div class="chips">
          {#if run?.running}
            <span class="chip accent">● Syncing over {run.via === "usb" ? "USB" : "Wi-Fi"}</span>
          {:else if run?.phase === "paused"}
            <span class="chip">❚❚ Sync paused</span>
          {:else if d.online && status}
            <span class="chip green">● Connected over {linkLabel(status.link.via)}</span>
          {:else}
            <span class="chip red">Not reachable · seen {ago(d.seen_at)}</span>
            <button class="chip outline" disabled={looking} onclick={() => void look()}>{looking ? "Looking…" : "Look again"}</button>
          {/if}
          {#if d.online && status?.battery != null}
            <span class="chip plain">Battery {status.battery}%{status.charging ? " · charging" : ""}</span>
          {/if}
          <span class="chip plain muted">Last sync {ago(d.synced_at)}</span>
          {#if !isActive}
            <button class="chip outline" onclick={() => void app.setActive(d!.device_id)}>Use for the library's badges</button>
          {/if}
        </div>
      </div>
      {#if !run?.showing}
        <div class="sync">
          <button
            class="btn btn-primary big"
            disabled={(!d.online && !overUsb) || !plan || planEmpty(plan) || !!run?.running}
            onclick={syncNow}
          >
            {plan && planEmpty(plan) ? "Up to date" : "Sync now"}
          </button>
          <span class="muted small">
            {#if !d.online && !overUsb}{usb ? "" : `${d.name} is offline`}{:else}{syncSub}{/if}
          </span>
          {#if usb && !overUsb}
            <button class="btn btn-outline btn-small" disabled={!!run?.running} onclick={() => void app.startSync(d!.device_id, usb!.root)}>Sync over USB</button>
          {/if}
        </div>
      {/if}
    </div>

    {#if run?.showing}
      <SyncPanel {run} device={d} />
    {:else}
      {#if run?.report && (run.phase === "done" || run.phase === "cancelled")}
        {@const r = run.report}
        <div class="result" class:warn={r.failed.length > 0} role="status">
          <span class="text">
            <span class="b">
              {run.phase === "cancelled" ? "Sync cancelled" : r.failed.length ? "Synced, with errors" : "Synced"} ·
              {plural(r.added.length, "file")} added · {r.removed.length} removed · {bytes(r.bytes)}
            </span>
            {#if r.library_pending}
              <span class="muted small">{d.name} updates its library once nothing plays and it is back on Home.</span>
            {/if}
            {#if r.removes_held}
              <span class="muted small">{plural(r.removes_held, "file")} waiting for your OK to leave: look at the plan and press Sync now.</span>
            {/if}
            {#each r.failed.slice(0, 4) as [path, err] (path)}
              <span class="err small ellipsis" title="{path}: {err}">{path.split("/").pop()}: {err}</span>
            {/each}
            {#if r.failed.length > 4}<span class="err small">and {r.failed.length - 4} more</span>{/if}
          </span>
          <button class="close" aria-label="Dismiss" onclick={() => run!.dismiss()}>×</button>
        </div>
      {/if}

      {#if status?.card.present}
        <section class="card storage" aria-label="Card storage">
          <div class="row-between">
            <span class="b">Card</span>
            <span class="muted">{bytes(status.card.total)} · {bytes(freeAfter(status.card, plan))} free after the next sync</span>
          </div>
          <StorageBar segments={cardSegments(status.card, app.podcastBytes, plan)} total={status.card.total} height={14} gap={2} label={storageLabel(status.card)} />
          <div class="legend">
            {#each cardSegments(status.card, app.podcastBytes, plan) as s (s.label)}
              <span style:color={s.color === "var(--line-2)" || s.color === "var(--text-2)" ? "var(--text-2)" : s.color === "var(--purple)" ? "var(--purple-2)" : s.color}>■ {s.label}</span>
            {/each}
          </div>
        </section>
      {:else if status}
        {#if usb}
          <section class="card storage">
            <span>{d.name}'s card is on this {computer} as a USB drive: sync, then {eject.toLowerCase()} it and {d.name} takes the changes.</span>
          </section>
        {:else}
          <section class="card storage"><span class="err">No card in {d.name}: put one in to sync.</span></section>
        {/if}
      {/if}

      <div class="two">
        <section class="card panel" aria-label="Next sync">
          <div class="row-between head2">
            <span class="h2">Next sync</span>
            {#if plan}<span class="muted">+{bytes(plan.add_bytes)} · {bytes(-plan.remove_bytes)}</span>{/if}
          </div>
          {#if !d.online}
            <p class="muted">The plan shows when {d.name} is back on this Wi-Fi.</p>
          {:else if planError && !plan}
            <p class="err">{planError}</p>
            <button class="btn btn-outline btn-small self" onclick={() => app.schedulePlan(0)}>Try again</button>
          {:else if !plan}
            <div class="loading"><Spinner label="Working out the plan" /></div>
          {:else if planEmpty(plan)}
            <p class="muted">Nothing to do: {d.name} has everything you switched on.</p>
          {:else}
            {#if !plan.fits}
              <p class="err">This doesn't fit: {bytes(plan.add_bytes - plan.remove_bytes - (plan.free ?? 0))} too much. Switch something off first.</p>
            {/if}
            {#if plan.removes.length && app.settings.ask_before_removing}
              <p class="muted small">Removes wait for you: Sync now carries them out.</p>
            {/if}
            <PlanList {plan} />
          {/if}
          {#if plan?.untracked.length}
            <p class="faint small">{plural(plan.untracked.length, "file")} on the card that this library doesn't know are left alone.</p>
          {/if}
        </section>

        <section class="card panel" aria-label="From {d.name}">
          <div class="row-between head2"><span class="h2">From {d.name}</span><span class="muted">latest first</span></div>
          {#if !journal}
            <div class="loading"><Spinner /></div>
          {:else if !journal.length}
            <p class="muted">Nothing yet. What you play, stop and heart on {d.name} shows up here after a sync.</p>
          {:else}
            <ul class="journal">
              {#each journal.slice(0, 12) as e (e.seq)}
                {@const l = journalLine(e)}
                <li><span class="icon" aria-hidden="true">{l.icon}</span><span class="jt">{l.text}</span><span class="when">{ago(e.at)}</span></li>
              {/each}
            </ul>
          {/if}
          <p class="faint small">Played episodes and positions land in Podcasts; hearts land in Favourites.</p>
        </section>
      </div>

      <FirmwareSection device={d} {hello} {usb} busy={!!run?.running} />

      <section class="settings" aria-label="Sync settings">
        <label class="set">
          <input type="checkbox" checked={app.settings.sync_while_charging} onchange={(e) => void app.saveSettings({ ...app.settings, sync_while_charging: e.currentTarget.checked })} />
          <span><span class="b block">Sync automatically</span><span class="muted small">When {d.name} is charging on this Wi-Fi</span></span>
        </label>
        <label class="set">
          <input type="checkbox" checked={app.settings.ask_before_removing} onchange={(e) => void app.saveSettings({ ...app.settings, ask_before_removing: e.currentTarget.checked })} />
          <span><span class="b block">Ask before removing</span><span class="muted small">Show the plan before anything leaves {d.name}</span></span>
        </label>
        <div class="set">
          <span class="grow"><span class="b block">Paired</span><span class="muted small">{app.info?.computer_name ?? "This computer"} · since {day(d.paired_at)}</span></span>
          <button class="btn btn-outline btn-small forget" onclick={() => void forget()}>Forget</button>
        </div>
      </section>
    {/if}
  {/if}
</Page>

<style>
  .head {
    display: flex;
    gap: 20px;
    align-items: center;
    flex-wrap: wrap;
    margin-bottom: 20px;
  }
  .who {
    flex: 1;
    min-width: 260px;
  }
  h1 {
    font-size: 26px;
    font-weight: 700;
  }
  .name-btn {
    all: unset;
    cursor: text;
    border-radius: 6px;
  }
  .name-btn:hover,
  .name-btn:focus-visible {
    box-shadow: 0 0 0 1px var(--line-2);
  }
  .rename {
    font: inherit;
    font-size: 26px;
    font-weight: 700;
    color: inherit;
    background: transparent;
    border: 1px solid var(--accent);
    border-radius: 6px;
    padding: 0 4px;
    width: 18ch;
  }
  .sub {
    margin-top: 4px;
  }
  .chips {
    display: flex;
    gap: 8px;
    margin-top: 10px;
    flex-wrap: wrap;
  }
  .chip {
    height: 26px;
    padding: 0 10px;
    border-radius: 13px;
    line-height: 26px;
    background: var(--fill);
    font-weight: 600;
  }
  .chip.plain {
    font-weight: 400;
  }
  .chip.green {
    background: rgba(60, 207, 124, 0.12);
    color: var(--green);
  }
  .chip.accent {
    background: rgba(255, 138, 61, 0.12);
    color: var(--accent);
  }
  .chip.red {
    background: rgba(255, 107, 97, 0.12);
    color: var(--red);
  }
  .chip.outline {
    background: transparent;
    border: 1px solid var(--fill-3);
    line-height: 24px;
    font-weight: 600;
  }
  .chip.outline:hover:not(:disabled) {
    background: var(--fill);
  }
  .chip.outline:focus-visible {
    border-radius: 13px;
  }
  .sync {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 6px;
  }
  .big {
    height: 40px;
    padding: 0 22px;
    border-radius: 20px;
    font-size: 14px;
  }
  .small {
    font-size: 12px;
  }
  .b {
    font-weight: 600;
  }
  .block {
    display: block;
  }
  .err {
    color: var(--red);
  }
  .result {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    padding: 12px 14px;
    border-radius: 12px;
    background: rgba(60, 207, 124, 0.08);
    border: 1px solid rgba(60, 207, 124, 0.35);
    margin-bottom: 20px;
  }
  .result.warn {
    background: rgba(255, 107, 97, 0.08);
    border-color: rgba(255, 107, 97, 0.45);
  }
  .result .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .close {
    width: 24px;
    height: 24px;
    border-radius: 6px;
    color: var(--text-2);
    font-size: 16px;
  }
  .storage {
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-bottom: 20px;
  }
  .row-between {
    display: flex;
    justify-content: space-between;
    gap: 12px;
  }
  .legend {
    display: flex;
    gap: 18px;
    flex-wrap: wrap;
    color: var(--text-2);
    font-size: 12px;
  }
  .two {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
    margin-bottom: 20px;
  }
  .panel {
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }
  .head2 {
    margin-bottom: 8px;
  }
  .h2 {
    font-weight: 600;
    font-size: 15px;
  }
  .panel p {
    margin: 4px 0;
    line-height: 1.4;
  }
  .self {
    align-self: flex-start;
  }
  .loading {
    display: grid;
    place-items: center;
    padding: 24px;
  }
  .journal {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .journal li {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: 40px;
    border-bottom: 1px solid var(--card);
  }
  .icon {
    width: 24px;
    text-align: center;
    color: var(--text-2);
    flex: none;
  }
  .jt {
    flex: 1;
    min-width: 0;
  }
  .when {
    color: var(--text-3);
    font-size: 12px;
    white-space: nowrap;
  }
  .settings {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
  }
  .set {
    flex: 1;
    min-width: 260px;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 16px;
    border-radius: 12px;
    background: var(--raised);
    border: 1px solid var(--line);
  }
  .set:focus-within {
    border-color: var(--line-2);
  }
  .set input {
    accent-color: var(--accent);
    width: 16px;
    height: 16px;
    margin: 0;
    flex: none;
  }
  .set input:focus-visible {
    box-shadow: none;
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
  .grow {
    flex: 1;
  }
  .forget {
    color: var(--red);
  }
  .skeleton {
    height: 92px;
    border-radius: 14px;
    background: var(--raised);
    border: 1px solid var(--line);
    margin-bottom: 20px;
  }
  .skeleton.tall {
    height: 300px;
    margin: 0;
  }
</style>
