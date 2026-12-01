<script lang="ts">
  import { app } from "../lib/app.svelte";
  import { nav } from "../lib/nav.svelte";
  import FolderList from "../components/FolderList.svelte";
  import ScanCard from "../components/ScanCard.svelte";
  import TitleBar from "../components/TitleBar.svelte";

  const paired = $derived(app.devices.length > 0);
  const computer = navigator.userAgent.includes("Mac") ? "Mac" : "computer";
</script>

<TitleBar title="Welcome to Q2-Tether" history={false}>
  {#snippet right()}
    <div class="steps" aria-label="Setup steps">
      <span class="step on" aria-current="step">1 Music</span>
      <span aria-hidden="true">—</span>
      <span class="step">2 {paired ? app.deviceName : "Pocket"}</span>
    </div>
  {/snippet}
</TitleBar>

<main class="welcome">
  <div class="wrap">
    <section class="intro" aria-label="What Q2-Tether does">
      <div class="brand">
        <span class="logo" aria-hidden="true">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"
            ><circle cx="3.1" cy="12" r="2.2" fill="currentColor" stroke="none"></circle><circle cx="20.9" cy="12" r="2.2" fill="currentColor" stroke="none"
            ></circle><path d="M3.1 12C6.2 4.3 8.9 4.3 12 12S17.8 19.7 20.9 12"></path></svg
          >
        </span>
        <span class="name">Q2-Tether</span>
      </div>
      <h1>Your music on this {computer},<br />the parts you choose on the Q2.</h1>
      <ul>
        <li>
          <span class="ic" aria-hidden="true"
            ><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"
              ><path d="M9 18V5l12-2v13"></path><circle cx="6" cy="18" r="3"></circle><circle cx="18" cy="16" r="3"></circle></svg
            ></span
          >
          <span><b>Plays your files where they are.</b> <span class="muted">Nothing is moved, renamed or converted.</span></span>
        </li>
        <li>
          <span class="ic" aria-hidden="true"
            ><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"></path></svg></span
          >
          <span><b>Pick what goes on the Q2.</b> <span class="muted">An album, a playlist, the latest episodes of a show.</span></span>
        </li>
        <li>
          <span class="ic" aria-hidden="true"
            ><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"
              ><path d="M5 12.5a10 10 0 0 1 14 0"></path><path d="M8.5 16a5 5 0 0 1 7 0"></path><circle cx="12" cy="19.5" r="1"></circle></svg
            ></span
          >
          <span><b>Syncs over Wi-Fi.</b> <span class="muted">When the Q2 is charging nearby, the originals go across.</span></span>
        </li>
      </ul>
    </section>

    <section class="card folders" aria-label="Music folders">
      <div>
        <h2>Where is your music?</h2>
        <div class="muted sub">Add the folders Q2-Tether should read. Read them again from Folders when you add music.</div>
      </div>
      <FolderList />
      <ScanCard />
      <div class="foot">
        <span class="faint small">Q2-Tether only reads these folders. It writes nothing into them.</span>
        <button class="btn btn-outline" disabled={!app.folders.length} onclick={() => nav.go({ name: "albums" })}>Open library</button>
        {#if !paired}
          <button class="btn btn-primary" disabled={!app.folders.length} onclick={() => (nav.go({ name: "device" }), (nav.pairing = true))}>Next: pair a Q2</button>
        {/if}
      </div>
    </section>
  </div>
</main>

<style>
  .steps {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--text-3);
    font-size: 12px;
  }
  .step {
    height: 22px;
    padding: 0 9px;
    border-radius: 11px;
    background: var(--card);
    line-height: 22px;
  }
  .step.on {
    background: var(--line);
    color: var(--text);
    font-weight: 600;
  }
  .welcome {
    flex: 1;
    min-height: 0;
    overflow: auto;
    display: flex;
    justify-content: center;
    padding: 56px 28px;
  }
  .wrap {
    width: 100%;
    max-width: 1080px;
    display: flex;
    gap: 56px;
    flex-wrap: wrap;
    align-items: flex-start;
  }
  .intro {
    flex: 1 1 340px;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 28px;
    padding-top: 8px;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .logo {
    width: 44px;
    height: 44px;
    border-radius: 12px;
    background: var(--accent);
    display: grid;
    place-items: center;
    color: var(--accent-ink);
  }
  .name {
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0.01em;
  }
  h1 {
    font-size: 36px;
    line-height: 1.15;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 18px;
    font-size: 15px;
    line-height: 1.4;
  }
  li {
    display: flex;
    gap: 14px;
    align-items: flex-start;
  }
  b {
    font-weight: 600;
  }
  .ic {
    width: 28px;
    height: 28px;
    flex: none;
    border-radius: 8px;
    background: var(--fill);
    display: grid;
    place-items: center;
    color: var(--accent);
  }
  .folders {
    flex: 1 1 520px;
    min-width: 0;
    padding: 22px 22px 20px;
    border-radius: 16px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  h2 {
    font-size: 18px;
    font-weight: 700;
  }
  .sub {
    margin-top: 4px;
  }
  .foot {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .foot .btn-outline {
    margin-left: auto;
  }
  .small {
    font-size: 12px;
  }
</style>
