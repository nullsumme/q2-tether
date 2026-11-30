/* Audited top windows: the name is the navigation allowlist, the class decides whether and how
 * position memory restores, and DRILL (iPod)
 * one whose rows open another list but draw no stock chevron (list_into). BUTTONS (iPod) marks a
 * dialog or page with no list: its own buttons are the rows. CHOICE marks a picker, which opens on
 * its checked option.
 * The builder rejects any name that is not a window name in the stock rootfs. CTX_DYNAMIC pages
 * never import another page's row; CTX_FIXED menus are never remembered: opened forward they
 * start at their top; CTX_FOLDER and CTX_LOCAL add a content fingerprint. */
{ "audiosetting_page", CTX_FIXED, 0 },
{ "sortselect_dialog", CTX_DYNAMIC, CHOICE }, /* also the hold menu */
{ "folder_page", CTX_FOLDER, 0 },
{ "home_page", CTX_DYNAMIC, DRILL },
{ "coverflow_page", CTX_DYNAMIC, 0 }, /* runtime window (src/ui/coverflow/coverflow.c) */
{ "photos_page", CTX_DYNAMIC, 0 },    /* runtime window (src/ui/media/photos.c) */
{ "games_page", CTX_DYNAMIC, 0 }, /* runtime window (src/ui/media/games.c) */
{ "mostplayed_page", CTX_FIXED, 0 }, /* runtime window (src/ui/library/library_lists.c); fixed: the hold menu */
{ "shuffle_page", CTX_DYNAMIC, 0 },   /* runtime window (src/ui/library/library_lists.c) */
{ "playlistedit_page", CTX_DYNAMIC, 0 },
{ "chapters_page", CTX_DYNAMIC, 0 }, /* runtime chapter list */
{ "upnext_page", CTX_DYNAMIC, 0 },   /* runtime window (src/ui/core/navigation.c) */
{ "ratings_page", CTX_DYNAMIC, 0 },   /* runtime window (src/ui/library/ratings.c) */
{ "era_page", CTX_DYNAMIC, 0 },       /* runtime window (src/ui/library/library_lists.c) */
{ "era_albums_page", CTX_DYNAMIC, 0 }, /* runtime window (src/ui/library/library_lists.c) */
{ "rated_page", CTX_FIXED, 0 },      /* runtime window (src/ui/library/ratings.c); fixed: the hold menu */
{ "longsongs_page", CTX_FIXED, 0 },  /* runtime window (src/ui/library/library_lists.c); fixed: the hold menu */
{ "podcasts_page", CTX_DYNAMIC, 0 },   /* runtime window (src/ui/library/podcasts.c) */
{ "podshow_page", CTX_DYNAMIC, 0 },    /* runtime window (src/ui/library/podcasts.c) */
{ "battery_page", CTX_DYNAMIC, 0 },    /* runtime window (src/ui/system/battery.c) */
{ "album_page", CTX_LOCAL, 0 },
{ "albuminfo_page", CTX_LOCAL, 0 },
{ "allmusic_page", CTX_LOCAL, 0 },
{ "artistinfo_page", CTX_LOCAL, 0 },
{ "localclass_page", CTX_LOCAL, 0 },
{ "playlist_page", CTX_LOCAL, DRILL },
{ "localmusic_page", CTX_FIXED, 0 },
{ "playerjumpinfo_page", CTX_DYNAMIC, 0 },
{ "playermore_page", CTX_DYNAMIC, 0 },
{ "playerqueue_page", CTX_DYNAMIC, 0 },
{ "dsdoutput_page", CTX_FIXED, CHOICE },
{ "filter_page", CTX_FIXED, CHOICE },
{ "memplay_page", CTX_FIXED, CHOICE },
{ "playmode_page", CTX_FIXED, CHOICE },
{ "playset_page", CTX_FIXED, 0 },
{ "equalizer_page", CTX_DYNAMIC, 0 }, /* PEQ list editor */
{ "replaygain_page", CTX_FIXED, CHOICE },
{ "usbvol_page", CTX_FIXED, CHOICE },
{ "specfolder_page", CTX_DYNAMIC, 0 },
{ "about_page", CTX_FIXED, 0 },
{ "autotime_page", CTX_FIXED, CHOICE },
{ "bluetooth_page", CTX_DYNAMIC, 0 },
{ "btquality_page", CTX_FIXED, CHOICE },
{ "datetime_page", CTX_FIXED, CHOICE },
{ "display_page", CTX_FIXED, 0 },
{ "fwupdate_page", CTX_FIXED, 0 },
{ "updatemusic_page", CTX_FIXED, 0 }, /* Update Library */
{ "keylock_page", CTX_FIXED, CHOICE },
{ "language_page", CTX_FIXED, CHOICE },
{ "lighttime_page", CTX_FIXED, CHOICE },
{ "netservice_page", CTX_FIXED, 0 },
{ "powermanager_page", CTX_FIXED, 0 },
{ "reset_page", CTX_FIXED, 0 },
{ "screensaver_page", CTX_FIXED, CHOICE },
{ "standby_page", CTX_FIXED, CHOICE },
{ "synclink_page", CTX_FIXED, 0 },
{ "sysset_page", CTX_FIXED, 0 },
{ "wifi_page", CTX_DYNAMIC, 0 },
{ "wifiset_page", CTX_DYNAMIC, 0 },
{ "search_dialog", CTX_DYNAMIC, 0 },
{ "confirminfo_dialog", CTX_DYNAMIC, BUTTONS },
/* A BUTTONS window must not contain a list: the window is the surface, so a list inside never is. */
{ "autoshutdown_dialog", CTX_DYNAMIC, BUTTONS },
{ "playlistsmore_page", CTX_DYNAMIC, BUTTONS }, /* a playlist's Rename, Delete and Edit */
