<script lang="ts">
  let { label = "Loading", size = 16 }: { label?: string; size?: number } = $props();
</script>

<span class="spin" role="status" aria-label={label} style:width="{size}px" style:height="{size}px"></span>

<style>
  .spin {
    display: inline-block;
    flex: none;
    border-radius: 50%;
    border: 2px solid var(--fill-2);
    border-top-color: var(--accent);
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
