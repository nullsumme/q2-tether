/* Display → Appearance → Shortcut's picker (navigation.c ringnav_display, as Theme's): the targets
 * in the order the row once cycled them, the chosen one checked. A press saves it (shortcut_set),
 * lays Home out again, writes the Shortcut row's label and goes back. A row's ctx: its value. */
#include "ui/core/navigation.h"

void coverflow_home_layout(void); /* coverflow.c */

static int shortcut_pick(void *ctx, event_t *event) {
    shortcut_set((int)(long)ctx);
    coverflow_home_layout();
    setting_text(SETTING_SHORTCUT);
    navigator_back();
    return 0;
}

void shortcut_rows(widget_t *view) {
    /* Favourites, Shuffle, Rated Albums, Playlists, Artists, Albums, Games, Podcasts, Audiobooks,
     * None */
    static const unsigned char fixed[] = { 3, 5, 4, 7, 1, 2, 6, 8, 9, SHORTCUT_NONE };
    int s = shortcut();
    for (unsigned k = 0; k < sizeof fixed; ++k)
        widget_set_text_utf8(list_row(view, s == fixed[k] ? "select" : "unselect", shortcut_pick,
                                      (void *)(long)fixed[k]),
                             tr(shortcut_names[fixed[k]]));
}
