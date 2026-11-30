<script lang="ts">
  let { value = $bindable(""), placeholder = "Search library", label = "Search library", width = 240 }: {
    value?: string;
    placeholder?: string;
    label?: string;
    width?: number;
  } = $props();
</script>

<label class="search" style:width="{width}px">
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"
    ><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-3.5-3.5"></path></svg
  >
  <input type="search" {placeholder} aria-label={label} bind:value onkeydown={(e) => e.key === "Escape" && (value = "")} />
</label>

<style>
  .search {
    display: flex;
    align-items: center;
    gap: 8px;
    height: 30px;
    padding: 0 10px;
    border-radius: 8px;
    background: var(--fill);
    color: var(--text-3);
  }
  .search:focus-within {
    box-shadow: 0 0 0 2px var(--accent);
  }
  input {
    flex: 1;
    min-width: 0;
    border: 0;
    background: transparent;
    color: var(--text);
    outline: none;
  }
  input::placeholder {
    color: var(--text-3);
  }
  input::-webkit-search-cancel-button {
    filter: invert(0.6);
  }
</style>
