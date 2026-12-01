<script lang="ts">
  import { app } from "../lib/app.svelte";
  import FolderList from "../components/FolderList.svelte";
  import Page from "../components/Page.svelte";
  import ScanCard from "../components/ScanCard.svelte";
</script>

<Page title="Folders">
  <div class="wrap">
    <div class="head">
      <h1>Folders</h1>
      <button class="btn btn-outline btn-small" disabled={!app.folders.length || !!app.scan} onclick={() => app.queueScan()}>Read all again</button>
    </div>
    <p class="muted">Q2-Tether reads these folders and plays the files where they are. It writes nothing into them.</p>
    <FolderList />
    {#if app.scan}<ScanCard />{/if}
  </div>
</Page>

<style>
  .wrap {
    max-width: 760px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .head {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  h1 {
    font-size: 24px;
    font-weight: 700;
    flex: 1;
  }
  p {
    margin: 0;
  }
</style>
