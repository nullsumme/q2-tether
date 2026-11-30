<script lang="ts">
  // The "On Pocket" pill switch with what switching costs or brings (design/companion/Album.html).
  let { on, title, sub, disabled = false, onchange }: {
    on: boolean;
    title: string;
    sub: string;
    disabled?: boolean;
    onchange: (on: boolean) => void;
  } = $props();
</script>

<button class="pill" class:on role="switch" aria-checked={on} {disabled} onclick={() => onchange(!on)}>
  <span class="knob-track"><span class="knob"></span></span>
  <span class="text">
    <span class="title">{title}</span>
    <span class="sub">{sub}</span>
  </span>
</button>

<style>
  .pill {
    height: 44px;
    padding: 0 16px 0 10px;
    display: flex;
    align-items: center;
    gap: 10px;
    border-radius: 22px;
    border: 1px solid var(--fill-3);
    background: transparent;
    text-align: left;
  }
  .pill.on {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .pill:focus-visible {
    border-radius: 22px;
  }
  .pill:disabled {
    opacity: 0.5;
  }
  .knob-track {
    width: 36px;
    height: 22px;
    border-radius: 11px;
    position: relative;
    flex: none;
    background: var(--line-2);
    transition: background 0.15s;
  }
  .on .knob-track {
    background: var(--accent);
  }
  .knob {
    position: absolute;
    top: 2px;
    left: 2px;
    width: 18px;
    height: 18px;
    border-radius: 9px;
    background: #fff;
    transition: left 0.15s;
  }
  .on .knob {
    left: 16px;
  }
  .text {
    display: flex;
    flex-direction: column;
    line-height: 1.2;
  }
  .title {
    font-weight: 700;
  }
  .sub {
    font-size: 11px;
    color: var(--text-2);
  }
</style>
