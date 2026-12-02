<script lang="ts">
  // The Device page's Firmware card (design/companion/Firmware.html): the installed firmware, "Install firmware…" with its
  // confirmation sheet (the file's version against the installed one, the warnings), then the install's progress:
  // Uploading N% → Confirm on your Q2 → Installing on the Q2… → how it ended. Over USB the file goes on the card.
  import { api, errorText } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import { warnings } from "../lib/firmware.svelte";
  import { bytes } from "../lib/format";
  import { eject } from "../lib/platform";
  import type { DeviceView, FirmwareFile, Hello, UsbCard } from "../lib/types";
  import ProgressBar from "./ProgressBar.svelte";
  import Spinner from "./Spinner.svelte";

  let { device, hello, usb, busy }: { device: DeviceView; hello: Hello | null; usb: UsbCard | null; busy: boolean } =
    $props();

  const name = $derived(device.name);
  const run = $derived(app.firmware[device.device_id] ?? null);
  const canInstall = $derived(!!hello && (hello.features ?? []).includes("firmware") && device.online);
  const installed = $derived(hello?.version ?? null);
  const status = $derived(device.status);

  let checking = $state(false);
  let pickError = $state<string | null>(null);
  /** The checked file the sheet asks about, and how it would go. */
  let asking = $state<{ file: FirmwareFile; via: "wifi" | "usb" } | null>(null);
  let dismissed = $state(false);
  let okButton: HTMLButtonElement | undefined = $state();

  const same = $derived(!!asking && asking.via === "wifi" && asking.file.version === installed);
  const flavorName = (f: FirmwareFile) =>
    f.flavor === "tether" ? "Tether firmware" : f.flavor === "stock" ? "Shanling firmware" : "Firmware";

  async function pick(via: "wifi" | "usb") {
    pickError = null;
    const path = await app.run(api.pickFile("Choose a firmware update", [{ name: "Firmware update", extensions: ["tar"] }]));
    if (!path) return;
    checking = true;
    try {
      asking = { file: await api.firmwareCheck(path), via };
      queueMicrotask(() => okButton?.focus());
    } catch (e) {
      pickError = errorText(e);
    } finally {
      checking = false;
    }
  }

  function go() {
    if (!asking || same) return;
    const { file, via } = asking;
    asking = null;
    dismissed = false;
    if (via === "usb" && usb) void app.copyFirmware(device.device_id, usb.root, file);
    else void app.installFirmware(device.device_id, file);
  }

  const showRun = $derived(!!run && !dismissed && (run.running || run.stage === "done" || run.stage === "failed"));

  type Step = { label: string; state: "done" | "now" | "todo" | "stopped" };
  const steps = $derived.by((): Step[] => {
    if (!run) return [];
    const labels =
      run.via === "usb"
        ? ["Copy to the card", eject, "TF card update on the Q2"]
        : ["Upload", "Confirm on the Q2", "Install", "Back on Wi-Fi"];
    const at = (
      {
        copying: 0,
        uploading: 0,
        confirm: 1,
        installing: 2,
        done:
          run.via === "usb"
            ? 1
            : ({ updated: 4, declined: 1, not_updated: 2, no_link: 2 } as const)[run.report?.outcome ?? "updated"],
        failed: { copying: 0, uploading: 0, confirm: 1, installing: 2, done: 0, failed: 0 }[run.reached],
      } as const
    )[run.stage];
    const ok =
      run.stage === "done" && (run.via === "usb" || run.report?.outcome === "updated" || run.report?.outcome === "no_link");
    return labels.map((label, i) => ({
      label,
      state: i < at ? "done" : i > at ? "todo" : run.running || ok ? "now" : "stopped",
    }));
  });

  const ended = $derived.by((): { tone: "good" | "warn" | "bad" | "plain"; title: string; text: string } | null => {
    if (!run || run.running) return null;
    const v = run.file?.version ?? "";
    if (run.stage === "failed") {
      if (run.error === "cancelled") {
        return {
          tone: "plain",
          title: "Stopped",
          text:
            run.via === "usb"
              ? "The card's update.tar wasn't changed."
              : `If ${name} still asks or is flashing, let it finish there; look again when it's back.`,
        };
      }
      return { tone: "bad", title: run.via === "usb" ? "Couldn't put it on the card" : "Not installed", text: run.error ?? "" };
    }
    if (run.via === "usb")
      return {
        tone: "good",
        title: `${v} is on the card`,
        text: `${eject} ${name}, then on the Q2 pick System Update → TF card update.`,
      };
    switch (run.report?.outcome) {
      case "updated":
        return { tone: "good", title: `Updated to ${run.report.version ?? v}`, text: `${name} is back and runs ${run.report.version ?? v}.` };
      case "declined":
        return {
          tone: "plain",
          title: "Cancelled on the Q2",
          text: `${name} still runs ${run.report.version ?? run.from ?? "its firmware"}. Its update screen also says no when the battery is low.`,
        };
      case "not_updated":
        return {
          tone: "warn",
          title: "Not updated",
          text: `${name} restarted with ${run.report.version ?? run.from}: the update wasn't installed.`,
        };
      case "no_link":
        return {
          tone: "warn",
          title: `Installing ${v} on the Q2`,
          text: `${name} is flashing Shanling's firmware and won't connect to this app again. Leave it alone until it restarts; put Tether back on from its card to use it here.`,
        };
    }
    return null;
  });
</script>

<section class="card fw" aria-label="Firmware">
  <div class="row-between">
    <span class="h2">Firmware</span>
    {#if installed}<span class="muted tnum">{installed}</span>{/if}
  </div>

  <div class="now">
    <span class="chip-icon" aria-hidden="true">⌁</span>
    <div class="grow">
      {#if hello}
        <div class="b">{hello.firmware || "Tether"}</div>
        <div class="muted small">
          {installed ? `Version ${installed} · protocol ${hello.tether} · on ${name}` : `On ${name}`}
        </div>
      {:else}
        <div class="b">Unknown</div>
        <div class="muted small">{name}'s firmware shows when it's on this Wi-Fi.</div>
      {/if}
    </div>
    {#if canInstall}
      <button class="btn btn-outline btn-small" disabled={checking || busy || !!run?.running} onclick={() => void pick("wifi")}>
        {checking ? "Checking…" : "Install firmware…"}
      </button>
    {/if}
    {#if usb}
      <button class="btn btn-outline btn-small" disabled={checking || busy || !!run?.running} onclick={() => void pick("usb")}>
        Copy firmware to the card…
      </button>
    {/if}
  </div>

  {#if hello && !(hello.features ?? []).includes("firmware") && !showRun}
    <p class="muted small note">Update the Q2's firmware from its card once to install from here.</p>
  {/if}
  {#if pickError}
    <p class="err small note" role="alert">{pickError}</p>
  {/if}

  {#if showRun && run}
    <div class="run" role="status">
      <ol class="steps">
        {#each steps as s (s.label)}
          <li class={s.state}><span class="dot" aria-hidden="true"></span>{s.label}</li>
        {/each}
      </ol>

      {#if run.running}
        {#if run.stage === "uploading" || run.stage === "copying"}
          <div class="row-between">
            <span class="b">{run.stage === "copying" ? "Copying" : "Uploading"} {Math.round(run.fraction * 100)}%</span>
            <span class="muted small tnum">{bytes(run.done)} of {bytes(run.size)} · {run.file?.version}</span>
          </div>
          <ProgressBar value={run.fraction} label="Firmware upload" />
        {:else if run.stage === "confirm"}
          <div class="line">
            <span class="big-icon" aria-hidden="true">?</span>
            <span class="grow">
              <span class="b block">Confirm on your Q2</span>
              <span class="muted small">{name} shows System Update: press OK there to install {run.file?.version}, or Cancel.</span>
            </span>
          </div>
        {:else if run.stage === "installing"}
          <div class="line">
            <Spinner label="Installing" size={22} />
            <span class="grow">
              <span class="b block">Installing on the Q2…</span>
              <span class="muted small">Leave {name} alone and don't turn it off: flashing takes a few minutes. When it has restarted, turn Sync on.</span>
            </span>
          </div>
        {/if}
        <div class="actions">
          <button class="btn btn-outline btn-small" disabled={run.stopping} onclick={() => void app.stopFirmware(device.device_id)}>
            {run.stage === "uploading" || run.stage === "copying" ? "Stop" : "Stop waiting"}
          </button>
        </div>
      {:else if ended}
        <div class="result {ended.tone}">
          <span class="text">
            <span class="b">{ended.title}</span>
            {#if ended.text}<span class="small">{ended.text}</span>{/if}
          </span>
          <button class="close" aria-label="Dismiss" onclick={() => (dismissed = true)}>×</button>
        </div>
      {/if}
    </div>
  {/if}
</section>

{#if asking}
  {@const f = asking.file}
  {@const usbCopy = asking.via === "usb"}
  <div class="scrim" role="presentation" onmousedown={(e) => e.target === e.currentTarget && (asking = null)}>
    <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="fw-title" tabindex="-1" onkeydown={(e) => e.key === "Escape" && (asking = null)}>
      <h2 id="fw-title">{usbCopy ? `Put firmware on ${name}'s card` : `Install firmware on ${name}`}</h2>
      <div class="compare">
        <div class="side">
          <span class="caps">On {name} now</span>
          <span class="ver tnum">{installed ?? "–"}</span>
          <span class="muted small ellipsis">{hello?.firmware ?? "Unknown firmware"}</span>
        </div>
        <span class="arrow" aria-hidden="true">→</span>
        <div class="side">
          <span class="caps">This update</span>
          <span class="ver tnum" class:stock={f.flavor !== "tether"}>{f.version}</span>
          <span class="muted small ellipsis">{flavorName(f)} · {bytes(f.size)}</span>
        </div>
      </div>
      <p class="faint small ellipsis file" title={f.path}>{f.path}</p>
      {#if same}
        <p class="err">{name} already runs {f.version}: its updater won't install the same version. Pick another update.</p>
      {/if}
      <ul class="warn-list">
        {#each warnings(f, name, asking.via) as w (w.text)}
          <li class:strong={w.strong}><span class="wi" aria-hidden="true">{w.strong ? "!" : "·"}</span>{w.text}</li>
        {/each}
        {#if !usbCopy && status?.battery != null}
          <li class="faint small"><span class="wi" aria-hidden="true"></span>Battery now {status.battery}%{status.charging ? " · charging" : ""}</li>
        {/if}
      </ul>
      {#if usbCopy}
        <p class="muted small">It goes on the card as update.tar. Then {eject.toLowerCase()} {name} and pick System Update → TF card update on it.</p>
      {:else}
        <p class="muted small">The update goes over Wi-Fi, then {name} asks on its screen before it installs anything.</p>
      {/if}
      <div class="sheet-actions">
        <button class="btn btn-outline" onclick={() => (asking = null)}>Cancel</button>
        <button
          class="btn"
          class:btn-primary={f.flavor === "tether"}
          class:danger={f.flavor !== "tether"}
          disabled={same}
          bind:this={okButton}
          onclick={go}
        >
          {usbCopy ? "Copy to the card" : f.flavor === "stock" ? "Install Shanling's firmware" : `Install ${f.version}`}
        </button>
      </div>
    </div>
  </div>
{/if}

<style>
  .fw {
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-bottom: 20px;
  }
  .row-between {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
  }
  .h2 {
    font-weight: 600;
    font-size: 15px;
  }
  .now {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .chip-icon {
    width: 36px;
    height: 36px;
    border-radius: 9px;
    background: var(--fill);
    display: grid;
    place-items: center;
    color: var(--accent);
    font-size: 18px;
    flex: none;
  }
  .grow {
    flex: 1;
    min-width: 0;
  }
  .b {
    font-weight: 600;
  }
  .block {
    display: block;
  }
  .small {
    font-size: 12px;
  }
  .note {
    margin: 0;
  }
  .err {
    color: var(--red);
    margin: 0;
  }
  .run {
    border-top: 1px solid var(--line);
    padding-top: 12px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .steps {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    gap: 18px;
    flex-wrap: wrap;
    font-size: 12px;
    color: var(--text-3);
  }
  .steps li {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .steps .dot {
    width: 8px;
    height: 8px;
    border-radius: 4px;
    background: var(--fill-2);
  }
  .steps .done {
    color: var(--text-2);
  }
  .steps .done .dot {
    background: var(--green);
  }
  .steps .now {
    color: var(--text);
    font-weight: 600;
  }
  .steps .now .dot {
    background: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-soft);
  }
  .steps .stopped {
    color: var(--text);
    font-weight: 600;
  }
  .steps .stopped .dot {
    background: var(--red);
  }
  .line {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .big-icon {
    width: 28px;
    height: 28px;
    border-radius: 14px;
    background: var(--accent-soft);
    color: var(--accent);
    display: grid;
    place-items: center;
    font-weight: 700;
    flex: none;
  }
  .actions {
    display: flex;
    justify-content: flex-end;
  }
  .result {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    padding: 12px 14px;
    border-radius: 12px;
    background: var(--fill);
    border: 1px solid var(--line-2);
  }
  .result.good {
    background: rgba(60, 207, 124, 0.08);
    border-color: rgba(60, 207, 124, 0.35);
  }
  .result.warn {
    background: rgba(255, 138, 61, 0.08);
    border-color: rgba(255, 138, 61, 0.4);
  }
  .result.bad {
    background: rgba(255, 107, 97, 0.08);
    border-color: rgba(255, 107, 97, 0.45);
  }
  .result .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
    line-height: 1.4;
  }
  .close {
    width: 24px;
    height: 24px;
    border-radius: 6px;
    color: var(--text-2);
    font-size: 16px;
  }
  .scrim {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: rgba(0, 0, 0, 0.62);
    display: grid;
    place-items: center;
    padding: 16px;
  }
  .sheet {
    width: 520px;
    max-width: 100%;
    padding: 22px;
    border-radius: 16px;
    background: var(--sheet);
    box-shadow:
      0 0 0 1px var(--line),
      0 30px 80px -20px rgba(0, 0, 0, 0.8);
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .sheet h2 {
    font-size: 16px;
    font-weight: 700;
  }
  .sheet p {
    margin: 0;
    line-height: 1.45;
  }
  .compare {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .side {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 12px 14px;
    border-radius: 12px;
    background: var(--raised);
    border: 1px solid var(--line);
  }
  .ver {
    font-size: 22px;
    font-weight: 700;
  }
  .ver.stock {
    color: var(--accent);
  }
  .sheet .file {
    margin-top: -6px;
  }
  .arrow {
    color: var(--text-3);
    font-size: 18px;
  }
  .warn-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
    line-height: 1.4;
  }
  .warn-list li {
    display: flex;
    gap: 10px;
  }
  .warn-list li.strong {
    padding: 10px 12px;
    border-radius: 10px;
    background: rgba(255, 107, 97, 0.08);
    border: 1px solid rgba(255, 107, 97, 0.45);
    color: var(--text);
  }
  .wi {
    width: 14px;
    flex: none;
    text-align: center;
    color: var(--text-2);
    font-weight: 700;
  }
  .strong .wi {
    color: var(--red);
  }
  .sheet-actions {
    margin-top: 4px;
    display: flex;
    justify-content: flex-end;
    gap: 10px;
  }
  .danger {
    background: var(--red);
    color: var(--red-ink);
    font-weight: 700;
  }
</style>
