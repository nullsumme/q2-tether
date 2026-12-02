<script lang="ts">
  // Pairing a Q2 (design/companion/Pair.html): pick the Q2 discovery found (or type its address), have it show a
  // six-digit code, type the code. Wrong codes, the lock after five, and the two-minute expiry each have their state.
  import { onDestroy, onMount, tick } from "svelte";
  import { api, errorText } from "../lib/api";
  import { app } from "../lib/app.svelte";
  import { clock } from "../lib/format";
  import { nav } from "../lib/nav.svelte";
  import { isWindows } from "../lib/platform";
  import type { PairingStarted } from "../lib/types";
  import DeviceGlyph from "./DeviceGlyph.svelte";
  import Spinner from "./Spinner.svelte";

  type Candidate = { device_id: string; name: string; host: string; detail: string; paired: boolean };

  let found = $state<Candidate[]>([]);
  let discovering = $state(true);
  let selected = $state<string | null>(null);
  let address = $state("");
  let connecting = $state(false);
  let addressError = $state<string | null>(null);

  let started = $state<PairingStarted | null>(null);
  let starting = $state(false);
  let startError = $state<string | null>(null);
  let expiresAt = $state(0);
  let nowMs = $state(Date.now());
  let digits = $state(["", "", "", "", "", ""]);
  let finishing = $state(false);
  let wrong = $state(0);
  let lastWrong = $state<string[] | null>(null);
  let locked = $state(false);
  let error = $state<string | null>(null);
  let boxes: HTMLInputElement[] = $state([]);
  let dialog: HTMLElement | undefined = $state();

  const timer = setInterval(() => (nowMs = Date.now()), 500);
  onDestroy(() => clearInterval(timer));

  const remaining = $derived(started ? Math.max(0, Math.round((expiresAt - nowMs) / 1000)) : 0);
  const expired = $derived(!!started && remaining === 0 && !finishing);
  const code = $derived(digits.join(""));
  const pick = $derived(found.find((f) => f.host === selected) ?? null);
  const time = $derived(new Date(nowMs).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }));

  onMount(() => {
    void discover();
    queueMicrotask(() => dialog?.querySelector<HTMLElement>("input, button")?.focus());
  });

  async function discover() {
    discovering = true;
    try {
      const list = await api.discover(1500);
      const paired = new Set(app.devices.map((d) => d.device_id));
      const add = list.map((f) => ({ device_id: f.device_id, name: f.name, host: f.host, detail: `Shanling Q2 · Tether ${f.tether} · ${f.host}`, paired: paired.has(f.device_id) }));
      const known = new Set(found.map((f) => f.host));
      found = [...found, ...add.filter((f) => !known.has(f.host))];
      if (!selected) selected = found.find((f) => !f.paired)?.host ?? null;
    } catch (e) {
      startError = errorText(e);
    } finally {
      discovering = false;
    }
  }

  async function connect(e: SubmitEvent) {
    e.preventDefault();
    const host = address.trim();
    if (!host) return;
    connecting = true;
    addressError = null;
    try {
      const h = await api.hello(host);
      const c = { device_id: h.device_id, name: h.name, host, detail: `${h.model} · Tether ${h.firmware} · ${host}`, paired: h.paired };
      found = [...found.filter((f) => f.host !== host), c];
      selected = host;
      address = "";
    } catch (err) {
      addressError = `No Q2 answered at ${host}: ${errorText(err)}`;
    } finally {
      connecting = false;
    }
  }

  async function start() {
    if (!pick) return;
    starting = true;
    startError = null;
    error = null;
    locked = false;
    wrong = 0;
    lastWrong = null;
    digits = ["", "", "", "", "", ""];
    try {
      started = await api.pairStart(pick.host);
      expiresAt = Date.now() + started.expires_in * 1000;
      await tick();
      boxes[0]?.focus();
    } catch (e) {
      startError = errorText(e);
    } finally {
      starting = false;
    }
  }

  async function finish() {
    if (code.length !== 6 || finishing || expired || locked) return;
    finishing = true;
    error = null;
    let refocus = false;
    try {
      const dev = await api.pairFinish(code);
      await app.loadDevices();
      if (app.devices.length === 1 || !app.settings.active_device) await app.setActive(dev.device_id);
      void app.lookForDevices();
      nav.pairing = false;
      nav.go({ name: "device", id: dev.device_id });
      app.say(`Paired with ${dev.name}`);
    } catch (e) {
      const msg = errorText(e);
      if (msg.includes("pairing_locked")) {
        locked = true;
      } else if (msg.includes("bad_code")) {
        wrong += 1;
        lastWrong = [...digits];
        digits = ["", "", "", "", "", ""];
        refocus = true;
      } else if (/expired|no pairing/i.test(msg)) {
        expiresAt = Date.now();
      } else {
        error = msg;
      }
    } finally {
      finishing = false;
    }
    if (refocus) {
      // The boxes are enabled again only now.
      await tick();
      boxes[0]?.focus();
    }
  }

  function input(i: number, e: Event) {
    const el = e.currentTarget as HTMLInputElement;
    const v = el.value.replace(/\D/g, "");
    if (v.length > 1) {
      // A pasted or fast-typed code.
      const chars = v.slice(0, 6 - i).split("");
      chars.forEach((c, k) => (digits[i + k] = c));
      boxes[Math.min(5, i + chars.length)]?.focus();
    } else {
      digits[i] = v;
      el.value = v;
      if (v && i < 5) boxes[i + 1]?.focus();
    }
    if (digits.every((d) => d)) void finish();
  }

  function key(i: number, e: KeyboardEvent) {
    if (e.key === "Backspace" && !digits[i] && i > 0) {
      digits[i - 1] = "";
      boxes[i - 1]?.focus();
      e.preventDefault();
    } else if (e.key === "ArrowLeft" && i > 0) boxes[i - 1]?.focus();
    else if (e.key === "ArrowRight" && i < 5) boxes[i + 1]?.focus();
    else if (e.key === "Enter") void finish();
  }

  function close() {
    nav.pairing = false;
  }
</script>

<div class="scrim" role="presentation" onmousedown={(e) => e.target === e.currentTarget && close()}>
  <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="pair-title" tabindex="-1" bind:this={dialog} onkeydown={(e) => e.key === "Escape" && close()}>
    <div class="top">
      <h2 id="pair-title">Pair a Q2</h2>
      <span class="muted">Two steps · stays on this Wi-Fi, nothing goes through the internet</span>
      <button class="x" aria-label="Close" onclick={close}>×</button>
    </div>

    <div class="content">
      <div class="steps">
        <!-- step 1 -->
        <div class="step">
          <div class="step-head">
            {#if pick}<span class="num done">✓</span>{:else}<span class="num">1</span>{/if}
            <span class="h">
              {#if discovering && !found.length}Looking for a Q2 on this Wi-Fi…{:else if pick}{pick.name} found on this Wi-Fi{:else if found.length}Pick your Q2{:else}No Q2 found on this Wi-Fi{/if}
            </span>
            {#if discovering}<Spinner size={14} label="Looking" />{:else}<button class="link" onclick={() => void discover()}>Look again</button>{/if}
          </div>
          <div role="radiogroup" aria-label="Q2s on this Wi-Fi" class="found">
            {#each found as f (f.host)}
              <label class="cand" class:on={selected === f.host}>
                <input type="radio" name="dev" value={f.host} bind:group={selected} disabled={!!started} />
                <DeviceGlyph size={26} />
                <span class="text"><span class="b">{f.name}</span><span class="muted small">{f.detail}</span></span>
                {#if f.paired}
                  <span class="ready muted">Paired already</span>
                {:else}
                  <span class="ready"><span class="dot"></span>Ready</span>
                {/if}
              </label>
            {/each}
          </div>
          <form class="manual" onsubmit={connect}>
            <span class="muted">Not listed?</span>
            <label class="field">
              <span class="sr-only">Address</span>
              <input type="text" placeholder="Type an address · 192.168.1.42 or pocket.local" bind:value={address} disabled={!!started} />
            </label>
            <button class="btn btn-outline btn-small" disabled={connecting || !address.trim() || !!started}>{connecting ? "Connecting…" : "Connect"}</button>
          </form>
          {#if addressError}<div class="err small">{addressError}</div>{/if}
          {#if isWindows && !discovering && !found.length}
            <div class="muted small">
              On Windows a VPN, or Wi-Fi set to Public network, can keep the Q2 from being found: set this Wi-Fi to
              Private network (Settings → Network &amp; internet → Wi-Fi → this network) and Look again, or type the
              Q2's address below.
            </div>
          {/if}
        </div>

        <!-- step 2 -->
        <div class="step">
          <div class="step-head">
            <span class="num" class:idle={!pick}>2</span>
            <span class="h">{pick?.name ?? "The Q2"} shows a six-digit code</span>
          </div>
          {#if !started}
            <div class="muted">Have it show the code, then type it here. It only works for two minutes and only on this Wi-Fi.</div>
            <button class="btn btn-primary self" disabled={!pick || starting} onclick={() => void start()}>
              {starting ? "Asking…" : `Show the code on ${pick?.name ?? "the Q2"}`}
            </button>
            {#if startError}<div class="err small">{startError}</div>{/if}
          {:else}
            <div class="muted">Type it here. It only works for two minutes and only on this Wi-Fi.</div>
            <div role="group" aria-label="Pairing code" class="code" class:bad={!!lastWrong && !code}>
              {#each digits as dgt, i (i)}
                <input
                  bind:this={boxes[i]}
                  type="text"
                  inputmode="numeric"
                  autocomplete="one-time-code"
                  maxlength="6"
                  value={dgt}
                  aria-label="Digit {i + 1}"
                  disabled={expired || locked || finishing}
                  oninput={(e) => input(i, e)}
                  onkeydown={(e) => key(i, e)}
                  onfocus={(e) => e.currentTarget.select()}
                />
                {#if i === 2}<span class="dash" aria-hidden="true"></span>{/if}
              {/each}
              {#if finishing}<Spinner size={16} label="Checking the code" />{/if}
            </div>
            {#if !expired && !locked}
              <div class="faint small tnum" aria-live="polite">Code expires in {clock(remaining)}</div>
            {/if}
          {/if}
        </div>
      </div>

      <!-- the Q2's screen, as Tether draws it -->
      <figure>
        <div class="bezel">
          <div class="screen" role="img" aria-label={started ? `${started.name}'s screen: Pair with ${started.client_name}? It shows the code` : "The Q2's screen"}>
            <div class="status"><span class="tl">●–●</span><span>{time}</span></div>
            <div class="dim"></div>
            <div class="q2sheet" class:idle={!started}>
              <span class="mac" aria-hidden="true"
                ><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
                  ><rect x="4" y="5" width="16" height="11" rx="1.5"></rect><path d="M2 19h20"></path></svg
                ></span
              >
              <b>Pair with {started?.client_name ?? app.info?.computer_name ?? "this computer"}?</b>
              <span class="hint">Type this code on the computer</span>
              <span class="bigcode tnum">••• •••</span>
              <span class="exp tnum">{started ? `Expires in ${clock(remaining)}` : "Shows when you ask for a code"}</span>
              <div class="dont">✕ Don’t pair</div>
            </div>
          </div>
        </div>
        <figcaption class="faint small">On {pick?.name ?? "the Q2"} · the code is on its screen</figcaption>
      </figure>
    </div>

    {#if started && (lastWrong || expired || locked || error)}
      <div class="problems">
        <div class="caps">If it goes wrong</div>
        {#if locked}
          <div class="problem">
            <div class="ptext"><div class="b red">Too many wrong codes</div><div class="muted small">{started.name} stopped taking codes for this pairing</div></div>
            <button class="btn btn-outline btn-small accent" onclick={() => void start()}>Ask for a new code</button>
          </div>
        {:else if expired}
          <div class="problem">
            <div class="mini" aria-hidden="true">{#each digits as d, i (i)}<span class="gray">{d || "·"}</span>{/each}</div>
            <div class="ptext"><div class="b">The code ran out</div><div class="muted small">{started.name} waited two minutes</div></div>
            <button class="btn btn-outline btn-small accent" onclick={() => void start()}>Ask for a new code</button>
          </div>
        {:else if lastWrong}
          <div class="problem">
            <div class="mini" aria-hidden="true">{#each lastWrong as d, i (i)}<span class="redbox">{d}</span>{/each}</div>
            <div class="ptext" role="alert">
              <div class="b red">That isn’t {started.name}’s code</div>
              <div class="muted small">Check the screen and try again · {Math.max(0, 5 - wrong)} {5 - wrong === 1 ? "try" : "tries"} left</div>
            </div>
          </div>
        {/if}
        {#if error}<div class="err small" role="alert">{error}</div>{/if}
      </div>
    {/if}

    <div class="bottom">
      <span class="faint small">Pairing lets this computer send music to the Q2 and read what you played on it.</span>
      <button class="btn btn-outline" onclick={close}>Cancel</button>
      <button class="btn btn-primary" disabled={!started || code.length !== 6 || expired || locked || finishing} onclick={() => void finish()}>Pair</button>
    </div>
  </div>
</div>

<style>
  .scrim {
    position: fixed;
    inset: 52px 0 0 0;
    z-index: 40;
    background: rgba(0, 0, 0, 0.62);
    display: flex;
    justify-content: center;
    align-items: flex-start;
    padding: 28px 16px;
    overflow: auto;
  }
  .sheet {
    width: 100%;
    max-width: 1000px;
    border-radius: 16px;
    background: var(--sheet);
    box-shadow:
      0 0 0 1px var(--line),
      0 30px 80px -20px rgba(0, 0, 0, 0.8);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .top {
    height: 56px;
    flex: none;
    display: flex;
    align-items: center;
    gap: 12px;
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
    display: flex;
    gap: 28px;
    padding: 22px;
    flex-wrap: wrap;
  }
  .steps {
    flex: 1 1 420px;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 22px;
  }
  .step {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .step-head {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .num {
    width: 22px;
    height: 22px;
    border-radius: 11px;
    background: var(--accent);
    color: var(--accent-ink);
    display: grid;
    place-items: center;
    font-size: 12px;
    font-weight: 700;
    flex: none;
  }
  .num.done {
    background: var(--green);
    color: var(--green-ink);
  }
  .num.idle {
    background: var(--fill-2);
    color: var(--text-2);
  }
  .h {
    font-weight: 700;
    font-size: 15px;
  }
  .link {
    color: var(--accent);
    margin-left: auto;
    font-size: 12px;
  }
  .found {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .cand {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 14px;
    border-radius: 12px;
    border: 1px solid var(--line);
    cursor: pointer;
  }
  .cand.on {
    background: rgba(255, 138, 61, 0.08);
    border-color: var(--accent);
  }
  .cand input {
    accent-color: var(--accent);
    width: 16px;
    height: 16px;
    margin: 0;
  }
  .cand input:focus-visible {
    box-shadow: none;
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .ready {
    display: flex;
    align-items: center;
    gap: 6px;
    color: var(--green);
    font-size: 12px;
    font-weight: 600;
  }
  .dot {
    width: 7px;
    height: 7px;
    border-radius: 4px;
    background: var(--green);
  }
  .manual {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 0 2px;
  }
  .field {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    height: 32px;
    padding: 0 10px;
    border-radius: 8px;
    background: var(--fill);
  }
  .field:focus-within {
    box-shadow: 0 0 0 2px var(--accent);
  }
  .field input {
    flex: 1;
    min-width: 0;
    border: 0;
    background: transparent;
    outline: none;
  }
  .field input::placeholder {
    color: var(--text-3);
  }
  .self {
    align-self: flex-start;
  }
  .code {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .code input {
    width: 48px;
    height: 58px;
    border: 0;
    border-radius: 10px;
    background: var(--ground);
    text-align: center;
    font-size: 26px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    outline: none;
    box-shadow: inset 0 0 0 1.5px var(--fill-3);
    caret-color: var(--accent);
  }
  .code input:focus {
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .code.bad input {
    box-shadow: inset 0 0 0 1.5px var(--red);
  }
  .code.bad input:focus {
    box-shadow: inset 0 0 0 2px var(--red);
  }
  .code input:disabled {
    color: var(--text-3);
    box-shadow: inset 0 0 0 1.5px var(--fill-2);
  }
  .dash {
    width: 10px;
    height: 2px;
    background: var(--line-2);
  }
  figure {
    margin: 0;
    flex: none;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
  }
  .bezel {
    padding: 9px 8px;
    border-radius: 18px;
    background: #2a2a2e;
    box-shadow: inset 0 0 0 1px var(--fill-3);
  }
  .screen {
    width: 375px;
    height: 320px;
    position: relative;
    overflow: hidden;
    background: #000;
    color: var(--text);
    font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
    line-height: 1.25;
    border-radius: 3px;
  }
  .status {
    position: absolute;
    left: 0;
    right: 0;
    top: 0;
    height: 24px;
    font-size: 13px;
    font-weight: 600;
    text-align: center;
    padding-top: 4px;
  }
  .tl {
    position: absolute;
    left: 14px;
    top: 4px;
    color: var(--accent);
    font-size: 11px;
  }
  .dim {
    position: absolute;
    inset: 24px 0 0 0;
    background: rgba(0, 0, 0, 0.6);
  }
  .q2sheet {
    position: absolute;
    left: 8px;
    right: 8px;
    bottom: 8px;
    top: 34px;
    border-radius: 16px;
    background: var(--sheet);
    box-shadow: 0 0 0 1px var(--line);
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 16px 0 6px;
  }
  .q2sheet.idle {
    opacity: 0.45;
  }
  .mac {
    width: 36px;
    height: 36px;
    border-radius: 18px;
    background: var(--fill);
    display: grid;
    place-items: center;
    color: var(--accent);
  }
  .q2sheet b {
    margin-top: 10px;
    font-size: 16px;
    font-weight: 600;
  }
  .hint {
    margin-top: 3px;
    font-size: 12px;
    color: var(--text-2);
  }
  .bigcode {
    margin-top: 10px;
    font-size: 40px;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: var(--accent);
  }
  .exp {
    margin-top: 2px;
    font-size: 12px;
    color: var(--text-3);
  }
  .dont {
    align-self: stretch;
    margin: 12px 6px 0;
    height: 40px;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 0 12px;
    border-radius: 9px;
    background: var(--fill-2);
    font-size: 15px;
    color: var(--text);
  }
  .problems {
    padding: 0 22px 18px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .problem {
    padding: 12px 14px;
    border-radius: 12px;
    background: var(--raised);
    border: 1px solid var(--line);
    display: flex;
    align-items: center;
    gap: 14px;
    max-width: 560px;
  }
  .mini {
    display: flex;
    gap: 4px;
    flex: none;
  }
  .mini span {
    width: 22px;
    height: 28px;
    border-radius: 6px;
    display: grid;
    place-items: center;
    font-weight: 700;
    font-size: 13px;
    font-variant-numeric: tabular-nums;
  }
  .redbox {
    box-shadow: inset 0 0 0 1.5px var(--red);
  }
  .gray {
    box-shadow: inset 0 0 0 1.5px var(--fill-2);
    color: var(--text-3);
  }
  .ptext {
    flex: 1;
    min-width: 0;
  }
  .accent {
    border-color: var(--accent);
    color: var(--accent);
  }
  .bottom {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 14px 22px;
    border-top: 1px solid var(--line);
    background: var(--raised);
  }
  .bottom .btn-outline {
    margin-left: auto;
  }
  .bottom .btn {
    height: 34px;
  }
  .b {
    font-weight: 600;
  }
  .red,
  .err {
    color: var(--red);
  }
  .small {
    font-size: 12px;
  }
</style>
