<script lang="ts">
  // Settings (⌘, or the sidebar's Settings): Q2-Tether's own updates, as the Q2's Software Update has them. Version,
  // the update channel (Stable or Development), Update automatically, and Check for Updates with what it found
  // (app/src-tauri/src/update.rs): Install for a switch of channel, a download's progress, Restart to Update.
  import { onMount } from "svelte";
  import { app } from "../lib/app.svelte";
  import { bytes } from "../lib/format";
  import { nav } from "../lib/nav.svelte";
  import type { Channel } from "../lib/types";
  import ProgressBar from "./ProgressBar.svelte";
  import Segmented from "./Segmented.svelte";
  import Spinner from "./Spinner.svelte";

  const names: Record<Channel, string> = { stable: "Stable", dev: "Development" };
  const build = $derived(app.info?.build ?? null);
  const blocked = $derived(app.info?.update_blocked ?? null);
  const version = $derived(
    !build ? "" : build.channel === "dev" ? `${build.version} dev ${build.build}` : build.version,
  );
  const kind = $derived(!build?.channel ? "Local build" : `${names[build.channel]} channel`);
  const chosen = $derived(app.settings.update_channel);
  const switching = $derived(!!build && build.channel !== chosen);
  const u = $derived(app.update);

  let dialog: HTMLElement | undefined = $state();
  onMount(() => queueMicrotask(() => dialog?.querySelector<HTMLElement>("button")?.focus()));

  function close() {
    nav.settings = false;
  }

  async function setChannel(c: Channel) {
    if (c === chosen) return;
    await app.saveSettings({ ...app.settings, update_channel: c });
    if (!blocked) void app.checkForUpdates(c);
  }

  function setAuto(on: boolean) {
    void app.saveSettings({ ...app.settings, auto_update: on });
  }
</script>

<div class="scrim" role="presentation" onmousedown={(e) => e.target === e.currentTarget && close()}>
  <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="settings-title" tabindex="-1" bind:this={dialog}>
    <div class="top">
      <h2 id="settings-title">Settings</h2>
      <button class="x" aria-label="Close" onclick={close}>×</button>
    </div>

    <div class="content">
      <div class="caps">Q2-Tether</div>

      <div class="row">
        <div class="text"><div class="name">Version</div></div>
        <div class="value tnum">{version} · {kind}</div>
      </div>

      <div class="row">
        <div class="text">
          <div class="name">Update channel</div>
          <div class="sub">
            {#if chosen === "dev"}Every change to main, as soon as it builds. Newer, and sometimes broken.{:else}Released
              versions only.{/if}
          </div>
        </div>
        <Segmented
          label="Update channel"
          value={chosen}
          options={[
            { value: "stable", label: "Stable" },
            { value: "dev", label: "Development" },
          ]}
          onchange={(c) => void setChannel(c)}
        />
      </div>

      <div class="row">
        <div class="text">
          <div class="name" id="auto-name">Update automatically</div>
          <div class="sub">
            {#if switching}
              {build?.channel ? `This copy is a ${names[build.channel]} build: ` : "This is a local build: "}Check for
              Updates offers the {names[chosen]} build, which installs when you say so.
            {:else}
              Every 6 hours: a newer build downloads in the background and goes in when you restart or quit.
            {/if}
          </div>
        </div>
        <button
          class="switch"
          role="switch"
          aria-checked={app.settings.auto_update}
          aria-labelledby="auto-name"
          disabled={switching || !!blocked}
          onclick={() => setAuto(!app.settings.auto_update)}><span class="knob"></span></button
        >
      </div>

      <div class="row status" aria-live="polite">
        <div class="text">
          {#if blocked}
            <div class="sub">This copy doesn’t update itself: {blocked}.</div>
          {:else if u.phase === "checking"}
            <Spinner size={14} label="Checking for updates" />
          {:else if u.phase === "latest"}
            <div class="name">Q2-Tether is up to date</div>
          {:else if u.phase === "found"}
            <div class="name">Q2-Tether {u.offer.version} is available</div>
            <div class="sub">{names[u.offer.channel]} channel · {bytes(u.offer.size)}</div>
          {:else if u.phase === "downloading"}
            <div class="name">Downloading Q2-Tether {u.offer.version}</div>
            <ProgressBar value={u.got / u.offer.size} label="Download" width="240px" />
            <div class="sub tnum">{bytes(u.got)} of {bytes(u.offer.size)}</div>
          {:else if u.phase === "ready"}
            <div class="name">Q2-Tether {u.offer.version} is ready</div>
            <div class="sub">It installs when you quit, or restart now.</div>
          {:else if u.phase === "failed"}
            <div class="name red" role="alert">Couldn’t update</div>
            <div class="sub">{u.why}</div>
          {/if}
        </div>
        {#if !blocked}
          {#if u.phase === "found"}
            <button class="btn btn-primary btn-small" onclick={() => void app.installUpdate()}>Install</button>
          {:else if u.phase === "ready"}
            <button class="btn btn-primary btn-small" onclick={() => void app.restartToUpdate()}>Restart to Update</button>
          {:else}
            <button
              class="btn btn-outline btn-small"
              disabled={u.phase === "checking" || u.phase === "downloading"}
              onclick={() => void app.checkForUpdates()}>Check for Updates</button
            >
          {/if}
        {/if}
      </div>
    </div>
  </div>
</div>

<style>
  .scrim {
    position: fixed;
    inset: 0;
    z-index: 45;
    background: rgba(0, 0, 0, 0.62);
    display: grid;
    place-items: center;
    padding: 16px;
  }
  .sheet {
    width: 560px;
    max-width: 100%;
    border-radius: 16px;
    background: var(--sheet);
    box-shadow:
      0 0 0 1px var(--line),
      0 30px 80px -20px rgba(0, 0, 0, 0.8);
    overflow: hidden;
  }
  .top {
    height: 56px;
    display: flex;
    align-items: center;
    padding: 0 16px 0 22px;
    border-bottom: 1px solid var(--line);
  }
  h2 {
    font-size: 16px;
    font-weight: 700;
  }
  .x {
    margin-left: auto;
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: var(--fill);
    color: var(--text-2);
    font-size: 16px;
  }
  .content {
    padding: 18px 22px 22px;
    display: flex;
    flex-direction: column;
  }
  .caps {
    padding-bottom: 6px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 16px;
    min-height: 56px;
    padding: 10px 0;
    border-bottom: 1px solid var(--line);
  }
  .row:last-child {
    border-bottom: 0;
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .name {
    font-weight: 600;
  }
  .sub {
    font-size: 12px;
    color: var(--text-2);
  }
  .value {
    color: var(--text-2);
  }
  .red {
    color: var(--red);
  }
  .switch {
    width: 40px;
    height: 24px;
    flex: none;
    border-radius: 12px;
    background: var(--line-2);
    position: relative;
    transition: background 0.15s;
  }
  .switch[aria-checked="true"] {
    background: var(--accent);
  }
  .switch:disabled {
    opacity: 0.45;
  }
  .switch:focus-visible {
    border-radius: 12px;
  }
  .knob {
    position: absolute;
    top: 3px;
    left: 3px;
    width: 18px;
    height: 18px;
    border-radius: 9px;
    background: #fff;
    transition: left 0.15s;
  }
  .switch[aria-checked="true"] .knob {
    left: 19px;
  }
</style>
