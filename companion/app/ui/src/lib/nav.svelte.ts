// Where the user is: the current page and a back/forward history (the title bar's ‹ › and ⌘[ ⌘], Ctrl on Windows).

export type Route =
  | { name: "welcome" }
  | { name: "albums" }
  | { name: "album"; id: number }
  | { name: "artists"; id?: number }
  | { name: "songs" }
  | { name: "playlists"; id?: number | "favourites" }
  | { name: "folders" }
  | { name: "podcasts"; id?: number }
  | { name: "device"; id?: string }
  | { name: "now" };

class Nav {
  route = $state<Route>({ name: "albums" });
  back = $state<Route[]>([]);
  forward = $state<Route[]>([]);
  /** The pairing sheet, over whatever page is open. */
  pairing = $state(false);
  /** The settings sheet, likewise. */
  settings = $state(false);

  go(r: Route) {
    if (JSON.stringify(r) === JSON.stringify(this.route)) return;
    this.back = [...this.back.slice(-49), this.route];
    this.forward = [];
    this.route = r;
  }

  /** Changes the current page without a history entry (picking a row inside a page). */
  replace(r: Route) {
    this.route = r;
  }

  goBack() {
    const r = this.back.at(-1);
    if (!r) return;
    this.back = this.back.slice(0, -1);
    this.forward = [this.route, ...this.forward];
    this.route = r;
  }

  goForward() {
    const r = this.forward[0];
    if (!r) return;
    this.forward = this.forward.slice(1);
    this.back = [...this.back, this.route];
    this.route = r;
  }

  /** The sidebar row that is lit for the current page. */
  section = $derived.by(() => {
    const n = this.route.name;
    if (n === "album") return "albums";
    return n;
  });
}

export const nav = new Nav();
