// Keyboard movement in lists and grids: arrows move the focus between the container's items.

/** Up/Down (and Home/End) move focus between `selector` items inside the node. */
export function listKeys(node: HTMLElement, selector = "[data-row]") {
  function onkey(e: KeyboardEvent) {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    const t = e.target as HTMLElement;
    if (t.closest("input, select, textarea")) return;
    const items = [...node.querySelectorAll<HTMLElement>(selector)];
    if (!items.length) return;
    const i = items.findIndex((el) => el === t || el.contains(t));
    let n = i;
    if (e.key === "ArrowDown") n = Math.min(items.length - 1, i + 1);
    if (e.key === "ArrowUp") n = Math.max(0, i - 1);
    if (e.key === "Home") n = 0;
    if (e.key === "End") n = items.length - 1;
    if (n === i || n < 0) return;
    e.preventDefault();
    items[n].focus();
    items[n].scrollIntoView({ block: "nearest" });
  }
  node.addEventListener("keydown", onkey);
  return { destroy: () => node.removeEventListener("keydown", onkey) };
}

/** Arrows in all four directions between `selector` items laid out by a CSS grid. */
export function gridKeys(node: HTMLElement, selector = "[data-cell]") {
  function onkey(e: KeyboardEvent) {
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    const items = [...node.querySelectorAll<HTMLElement>(selector)];
    const i = items.findIndex((el) => el === e.target);
    if (i < 0) return;
    const cols = getComputedStyle(node).gridTemplateColumns.split(" ").filter(Boolean).length || 1;
    let n = i;
    if (e.key === "ArrowRight") n = i + 1;
    if (e.key === "ArrowLeft") n = i - 1;
    if (e.key === "ArrowDown") n = i + cols;
    if (e.key === "ArrowUp") n = i - cols;
    if (e.key === "Home") n = 0;
    if (e.key === "End") n = items.length - 1;
    if (n < 0 || n >= items.length) return;
    e.preventDefault();
    items[n].focus();
    items[n].scrollIntoView({ block: "nearest" });
  }
  node.addEventListener("keydown", onkey);
  return { destroy: () => node.removeEventListener("keydown", onkey) };
}

/** Whether a key press belongs to a text field (so global shortcuts leave it alone). */
export function typing(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  if (!t) return false;
  return !!t.closest('input:not([type="checkbox"]):not([type="radio"]), textarea, select, [contenteditable="true"]');
}
