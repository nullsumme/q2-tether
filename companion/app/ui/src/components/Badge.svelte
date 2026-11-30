<script lang="ts">
  import type { BadgeVariant } from "../lib/badges";

  let { text, variant = "dark", title = "", size = "small" }: {
    text: string;
    variant?: BadgeVariant;
    title?: string;
    size?: "small" | "large";
  } = $props();
</script>

<span class="badge {variant} {size}" {title}>{text}</span>

<style>
  .badge {
    flex: none;
    display: inline-block;
    height: 18px;
    padding: 0 6px;
    border-radius: 5px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.05em;
    line-height: 18px;
    white-space: nowrap;
  }
  .large {
    height: 20px;
    padding: 0 7px;
    line-height: 20px;
  }
  .dark {
    background: rgba(0, 0, 0, 0.72);
    color: var(--text);
  }
  .accent {
    background: var(--accent);
    color: var(--accent-ink);
  }
  .red {
    background: var(--red);
    color: var(--red-ink);
  }
  .green {
    color: var(--green);
    background: rgba(60, 207, 124, 0.12);
  }
  .outline {
    color: var(--text-2);
    box-shadow: inset 0 0 0 1.2px var(--line-2);
  }
  .outline-strong {
    color: var(--text);
    box-shadow: inset 0 0 0 1.2px var(--text-2);
  }
  .outline-accent {
    color: var(--accent);
    box-shadow: inset 0 0 0 1.2px var(--accent);
  }
  .outline-red {
    color: var(--red);
    box-shadow: inset 0 0 0 1.2px var(--red);
  }
  .faint {
    color: var(--text-3);
    box-shadow: inset 0 0 0 1.2px var(--fill-2);
  }
</style>
