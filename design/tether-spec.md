# Tether draft 5: the screen spec

Exact values from the prototype (`design/tether.html`, its `.screen` CSS and the `SCREENS` render code). The Q2 panel
is 375 x 320 px. All sizes are Q2 pixels. The prototype runs at http://localhost:8765/tether.html when the `design`
preview server is up (`.claude/launch.json`); its device screen is `#screen`.

## Glass

The Q2's glass hides each corner of the 375 x 320 panel outside a rounded rect of radius 80 (firmware `GLASS_R`).
At distance d (0..80) from the top or bottom edge it hides 80 - sqrt(80² - (80 - d)²) px at each side: 55 at d 4,
38 at 12, 23 at 24, 11 at 40, about 0 from 75. Rule: content stays inside the glass with 4 px slack (`GLASS_SLACK`);
cards in a corner follow it (concentric radii). The prototype's "Show the whole panel" button shows the full rectangle.

## Palette

| Token | Value | Use |
|---|---|---|
| ground | #000000 | every page |
| s1 | #161618 | cards: Home pane, hero rows, QS tiles |
| s2 | #26262a | selected row, QS round buttons, sliders' rest |
| s3 | #36363b | selected sheet row, icon circles, progress track |
| ln | #2c2c30 | 1 px lines |
| t1 | #f5f5f7 | primary text |
| t2 | #a1a1a6 | second lines, values |
| t3 | #6e6e73 | position count, chevrons, section labels |
| ac | #ff8a3d | accent (firmware: the theme's tangerine accent) |
| ack | #1f0e00 | text on accent |
| red | #ff6b61 | removing only |

Font: Helvetica Neue (firmware: the system face). Weights: 600 = bold where noted.

## Status bar (done, cfd3f3f4)

24 px. Play state 10 px at x 56, y 7. Time centred, 13 px 600. Right group's right edge 56 from the right: Wi-Fi 16 px,
"58%" 12 px 500, battery 24 x 13. No wordmark. (The firmware's bar keeps its glass margin, 54 px each side, shared
with Minimal and Modern.)

## Home

Menu: rows 40 px from y 8 (client), x 0..170, label at x 32, 14 px 500, letter-spacing 0.12 em, caps, t2;
selected t1 600 with a 6 px accent dot at x 16, y +17. Order: NOW PLAYING (only when something is loaded), LIBRARY,
PODCASTS, TETHER, COVER FLOW, STREAMING, SETTINGS. A badge after a label: 18 px pill, accent, 11 px 700 number
(PODCASTS: new episodes; LIBRARY: new albums).

Pane: a card at left 170, top 6, right 8, bottom 8 of the client (197 x 282), s1, corner radii TL 14, TR 32, BR 72
(concentric with the glass), BL 14; a picture across its top takes the same top corners. What it shows follows the
selected row:
- LIBRARY: a 2 x 2 mosaic of the 4 newest albums' covers, 98 px each, 1 px black gaps, at the card's top; text block
  at left 12, right 34 (clear of the round foot), bottom 12: "17 albums" 15 px 600 t1; "181 songs" 13 px t2; "Nothing new" 13 px t2 or
  "3 new since the last sync" in accent.
- NOW PLAYING: the cover fills the card's top (197 px), the ground the cover's colour; text block (left 12, right 34):
  title 15 px 600, artist 13 px t2, a 3 px progress bar (white on 20% white), 10 px below.
- PODCASTS: one show's cover (or a mosaic); "2 shows", "1 new episode" (accent), "1 started · 12 min left".
- Other rows (Cover Flow, Streaming, Settings): centred column from top 70: a 60 px rounded square (radius 17, s3)
  with a 30 px line icon, 14 px below it the name 15 px 600, then a line 13 px t2: "17 albums, cover by cover",
  "Tidal, Qobuz and radio" / "Needs Wi-Fi", "Sound, display, Wi-Fi".
- TETHER: a 96 px ring (progress, 4 px stroke, #36363b track) with a 34 px icon, then "Synced 5 h ago" 15 px 600,
  "Home Hub · online" 13 px t2; at the bottom a 6 px storage bar and "39.8 GB free".

## Lists

Header: 36 px under the bar. Back chevron 8 x 14 at x 22, y 11, t2, 2 px stroke (only below the top level). Title
centred, 16 px 600, padded 56 px each side, ellipsised. Position "1/8" at right 22, y 11, 12 px 500 t3, shown when
the list has more than 5 rows.

Rows (under the header, 260 px of room = five 52 px rows). The selected row ends by screen y 284 (224 px from the
list's top; firmware: the set's `list_end` 260): the rows below it peek out under the glass, and the last row scrolls
up to there.
- A row's box is inset 6 px left and right and 2 px top and bottom (a 52 px row draws a 48 px box), radius 10. Selected:
  s2. Padding: 10 px left, 14 px right; 12 px between the lead, the text and the tail.
- Heights: icon 52, art 56, track 46, episode 56, item 52 (44 without a second line), toggle 52, progress 56,
  section label 30, hero 112, head (album card) 96.
- Lead: icon tile 32 x 32 radius 9 in the row's colour, a 19 px white line icon; or a cover 40 x 40 radius 5; or a
  track number column 22 px, 13 px t3 (the playing track: a 14 x 12 accent EQ glyph).
- Text: title 16 px t1, ellipsised; second line 13 px t2, 3 px below.
- Tail: a value 13 px t2 (counts: "17"); tags; a chevron 7 x 12, t3, 2 px stroke.
- Tags: 18 px high, radius 5, 6 px padding, 11 px 700, letter-spacing 0.05 em: NEW (accent fill, ack text),
  PLAYED (t2 text, 1.2 px t3 outline), LEAVING (red text and outline). "3 NEW" for counts.
- The playing track's title in accent.
- Scroll bar: 3 px wide at right 5, radius 2, t3, at least 18 px long, only when the list overflows; its track is
  196 px from the list's top (screen 60 to 256), ending above the glass.
- Section label rows (30 px): 12 px 600 caps, letter-spacing 0.1 em, t3, bottom-aligned 5 px, 12 px in.

Library rows and their tile colours: Shuffle All #3d63c9 (no tail), Artists #c0455b (count), Albums #c9762a (count,
"n NEW"), Songs #bf4a85 (count), Podcasts #8a4fc4 ("n NEW"), Recently Added #2e9467, Playlists #2f86ad,
Folders #5d6470.

## Podcasts

Shows list (header "Podcasts"): one 56 px art row per show (the card's Podcasts/<show>/ folders): 40 px cover radius 5 (the
show's folder image or an episode's embedded art; else a dark tile with the podcast icon), title = the show's name,
second line "3 episodes" (13 px t2; the prototype adds "· keeps 5", a hub rule the firmware doesn't know: leave it out),
a "2 NEW" accent tag when it has unplayed episodes the firmware can tell apart, a chevron.

A show's page (header: the show's name): a 96 px head card like the album page's (72 px cover, name 17 px 600, a line
14 px t2, a 12 px t3 meta line "3 episodes · 2 h 10 min"); then 56 px episode rows, newest first: an 8 px dot lead (accent
filled = new/unplayed, accent ring = started, none = played), title 16 px, second line 13 px t2 "#12 · 42 min" or
"#12 · 18 min left" when started; tags NEW (accent) or PLAYED (outlined, row text t2); a started episode has a 2 px
progress line at the row's foot (left 32, right 14, s3 track, accent fill). Centre plays the episode (resuming where
it stopped if the firmware keeps a position).

## Album page

Header title: the album's name. First row (head, 96 px): cover 72 x 72 radius 7 at 8 px in, 14 px gap, then
title 17 px 600 (up to 2 lines), artist 14 px t2, meta 12 px t3 "12 songs · 47 min · ALAC 24/48". Then track rows
(46 px): number, title, length "4:55" as the value. No "Play All" row.

## Now Playing

Ground: the cover's colour (done, np_ground). Cover 184 x 184 at 16, 10 (client), radius 10.
Right column from x 214 to 357 (right 18), top 14:
- count line: "1 of 12" 12 px at 62% white, then a format chip: 17 px high, radius 4, 1 px inset outline at 35%
  white, 10 px 700, letter-spacing 0.05 em, "ALAC 24/48".
- 12 px below: title 18 px 600, up to two lines, line height 1.2.
- 6 px below: artist 15 px at 82% white. 5 px below: album 12 px caps, letter-spacing 0.08 em, 58% white.
- At y 162: heart, shuffle, repeat icons 22 px, 14 px apart, 62% white (on: accent, filled).
Progress: a 4 px bar, radius 2, at 14..361, y 208, 20% white track, white fill. Times at y 218, 12 px at 62% white,
elapsed left, "−4:55" right; "Paused" centred in t1 600 while paused.
Up next card: 22..353 (left and right 22), y 238 (client), 36 px, a pill (radius 18), 8% white, 16 px side padding;
"Up next" 13 px at 58% white, then the title, a chevron at the right. No page dots, no More button. The wheel swaps the progress bar for a volume row (speaker icon, a
6 px accent bar, the number).

## Options sheet

Scrim 60% black over the page. Sheet: left/right 10, bottom 16, top corners radius 16, bottom corners radius 48
(following the glass), #1c1c1f, a 1 px #2c2c30 ring, 18 px bottom padding. Head 56 px: a 36 px cover radius 5 at 14 px in, 10 px gap, title 15 px 600, line 12 px t2; a 1 px ln line
under it. Options from 4 px below: 40 px rows inset 6, radius 9, 12 px padding, an 18 px t2 icon, 12 px gap, 15 px
label; selected s3. A group label "TETHER" 26 px, 11 px 600, letter-spacing 0.1 em, t3, at 18 px in, before the
Tether options (whose icons are accent; Remove in red). At most 222 px of options in the prototype, then it scrolls;
the firmware stops the sheet's top at the bar's foot (202 px of options under the 24 px bar), as a taller sheet's
head would sit under the glass.

## Quick Settings

Black page. Two tiles at y 10 (client), 166 x 64, at x 14 and 195, radius 16, s1: a 38 px circle (s3; on: accent with
ack icon) 12 px in, then the name 15 px 600 and a line 12 px t2 ("Off", the network's name, "5 h ago"). Wi-Fi and
Sync. Four round buttons at y 84, 52 px circles (s2; on: t1 fill with a black icon), labels 12 px t2 6 px below,
centred in 84 px columns: Bluetooth, High Gain, Stay Online, Touch Lock. Two sliders 40 px high, radius 12, s2,
x 14..361, at y 172 (brightness) and 220 (volume): fill #e5e5ea (accent while the wheel adjusts it), an icon at 12 px
in, the value at right 12, 13 px 600. A grab handle 36 x 4 at y 280, t3. Focus ring: 2 px accent.

## Toast (done)

Pill at the top over the bar, 13 px, at most 240 px wide (inside the glass's top corners); firmware: 17 px text,
the box 2 px down, its lines 14 px in from the widest box's sides (dialog.toast.y, .px, .w).


# Glass-native (2026-11-29)

The screens below replace the fitted numbers above under the Tether theme; mock: design/tether-glass.html.

## Glass-native lists, status bar and toasts (Tether)

Only the Tether theme changes; Classic, Minimal and Modern draw as before.

### Status bar: the crown

| What | Q2 px |
|---|---|
| Bar | 24 high, unchanged |
| Time | centred on the bar, as before (16 px stock face, box 105 wide) |
| Left group | right-aligned, ends at x 162, items 16 high at top 4, gap 6: sync mark (13 px sync icon + "42%" 12 px, accent) then the play/pause glyph |
| Sync mark | only while the Tether link runs; the % only while a sync moves (item/of) |
| Right group | from x 213, gap 6: Wi-Fi, "58%" 12 px, battery body 22 × 12 + 2 px nub |
| Nothing else | Bluetooth, EQ, the Q2 mark, the sample rate and a card app's icon stay off the crown |
| Geometry keys | `crown_left="162" crown_right="213" batt_w="22" batt_h="12"`; `bar.battery.px="12"` |

### Toasts

| What | Q2 px |
|---|---|
| Place | over the bar, which it hides while it shows (the bar's strip cleared to the page) |
| Top | 4 |
| One line | capsule h 24, r 12, padding 0 14 |
| Wrapped | r 20, padding 4 16, lines 16 apart |
| Width | the text's, at most 236 (wrapped lines 204) |
| Text | 13 px t1 on #2c2c30 with a 1 px #3a3a3f ring |
| Keys | `dialog.toast y="4" px="13" w="236" pill="24"` |

### Lists (every list page: Library, Albums, Songs, Artists, Podcasts, a show, an album, Up Next, Settings)

| What | Q2 px |
|---|---|
| Band | y 60–284 (header foot to list_end); only whole rows draw there, a row the band would cut isn't drawn |
| Scrolling | the wheel scrolls so rows stay whole: the selection may reach the band's top or lowest whole slot (no reading margin); the end of a list may scroll past stock's end to a row edge |
| Touch | a drag clips at 284 and, at rest, glides to the nearer row edge |
| Selection | capsule inset 10 left/right, 2 top/bottom, r 16 (`list.selection inset_x="10" inset_y="2" radius="16"`) |
| Row content | padding 10 / 14 inside the capsule: lead (tile 32, cover 40, number, dot) at x 20, text after it +12, chevron's middle 27 from the right (ends 351), text ends 332 |
| Head card (album, show) | cover 72 at x 18 |
| Chin | centred pill, top 288, h 26, r 13, max 220, s1 (#161618; light #f2f2f7); `v` 9 × 6 t3 + 7 + the next row's title 13 px t2, accent when that row is the playing song; padding 13; only when a row follows (`list.chin top="288"`) |
| Scroll bar | x 366, 3 wide, track y 84–236, thumb the band's share (224 / content), min 18 |
| Header | unchanged: back x 22, title 16/600 centred, count right 22 |

## Home (glass-native)

Theme keys `home.rows.glass` (the menu, `src/ui/home/home_menu.c`) and `home.pane.glass` (the pane,
`coverflow.c home_card`), both Tether's; Classic, Minimal and Modern lay Home out as before. Split only (Full and
Carousel keep their layouts).

Menu: rows 38 px (geometry `home_row`), centred on the screen's y 160: n shown rows run from 160 − 19 n (7 rows:
y 27–293; 6 with Now Playing: 46–274; 5: 65–255). Each row's 6 px dot sits on the curve 18 px inside the glass:
dot x = 80 − sqrt(62² − (80 − d)²), rounded, d the row centre's distance from the nearer top or bottom edge, 18 where
d ≥ 80 (7 rows: 28, 18, 18, 18, 18, 18, 28; 6 rows: 20, 18, 18, 18, 18, 20; 5 rows: all 18). The dot is y +16 in its
row. Label x = dot x + 16, ending at x 176 (2 px before the pane). Labels, fonts, caps and inks as before (selected
white, others the muted grey). Recomputed whenever Home lays out (Now Playing's row coming or going, a hidden row,
the setting).

Home Menu (Display → Appearance → Home Menu: Curve / Drum; config.ini `[IPOD] HOMEMENU`, 0 Curve (default), 1 Drum;
the row shows only under Tether, applied at once):
- Curve: the rows stay; the dot moves from row to row. Its ends bump, then go round, as every list's.
- Drum: seven 38 px slots from y 27 (the same dot curve); the selection always in the middle slot (y 141–179) and the
  menu turns round it, the row after the last being the first. With fewer than seven rows, up to three above and
  three below, the odd one below (6 rows: 2 above, 3 below). Labels by distance from the selection: t1 #f5f5f7,
  #a1a1a6, #6e6e73, #4a4a4f (0, 1, 2, 3 away). A seam, 8 × 2 t3 (#6e6e73), radius 1, at x dot − 1, 1 px over the top
  of the first row's slot, where the list starts again (none when the first row is in the top slot). The wheel goes
  round at the ends at once (no bump). A tap on a row opens it as before.

Pane: a D at x 178, y 30 (client 6), 189 × 282, s1, radii TL 16, TR 72, BR 72, BL 16: its right corners are the
glass's at inset 8. Its contents are centred:
- LIBRARY: the four newest albums' covers 70 px, 2 × 2 with a 2 px gap (the card's colour), the 142 px square at
  card (23, 35), corners r 10; "N albums" 15 px bold t1 and "N songs" 13 px t2, centred 12 px in from the card's
  sides, from card y 191, 3 px apart.
- NOW PLAYING: the card in the cover's colour; the cover 142 px at card (23, 37), r 8 (a missing cover: the s3 tile
  with the note); title 15 px bold and artist 13 px t2 centred from card y 193; a 3 px bar 121 wide at card (34, 244),
  white on 20 % white.
- PODCASTS, COVER FLOW, SETTINGS: as before (a 60 px s3 tile r 17 with its icon, the name 15 px bold, a line 13 px
  t2), the block (111 px) centred down and across the card (tile at card y 85).
- STREAMING's list open on Home: the service's icon and name, centred on the card.

Not in the firmware (the mock's): the TETHER row and its ring pane, the badges, and the Library's third line
("3 new since the last sync"): there is no count of new albums or episodes yet.

## Now Playing (glass-native)

Ground: the cover's colour, flat. Cover 16, 34 (screen), 184 x 184, radius 10. Meta column x 214–353 (22 from the
right), top 38: "3 of 12" 12 px at 62% white with the format chip after it, the title 18 px 600 on up to two lines,
the artist 15 px at 82%, the album 12 px spaced capitals at 58%. Heart, shuffle and repeat 22 px line marks at y 186,
14 apart. Progress x 16–359 at y 232, 4 high, radius 2, white over white at 20%; times 12 px at 62% at y 242, the
time left after a minus sign, "Paused" between them while paused. Up next is a pill centred in the chin: top 264,
36 high, radius 18, white at 8%, 16 px in from its ends, "Up next" 13 px at 58%, 8 px, the title 13 px t1, 8 px, a
7 x 12 chevron; as wide as its content, at most 287 (the title cut with an ellipsis). Nothing after the track: no
pill.

## Now Playing, volume

While the wheel turns the volume (stock's volume dialog, for as long as stock keeps it open) the meta column shows a
dial instead of the meta and the marks; the cover, progress bar, times and Up next stay. The column's ground (x 204
to the edge, y 34–228) is the cover's colour. Dial: centre 283.5, 123, radius 57, stroke 6, round caps, from 135° to
405° (0° at 3 o'clock, clockwise); track white at 20% over the ground, the level in the accent. Max Volume, when it
holds the volume below the top, is a 2 px tick in t1 from 3 to 8 px outside the track at its angle. The number 34 px
600 centred, its 40 px line from y 113; a 20 px speaker (the Quick Settings volume drawing) at 62% white, 32 px above
the dial's centre. Light Mode: the same in its ink.

## Options sheet

Scrim black at 60%. Sheet x 8–367, bottom 312 (8 px from the panel's sides and foot, concentric with the glass),
#1c1c1f, a 1 px #2c2c30 ring; top corners radius 36, bottom corners radius 72. Its top is never above y 32. Head 54:
a 36 px cover radius 5 at 16 px in, 10 px gap, the title 15 px 600 and the line 12 px t2 centred as a pair, a 1 px ln
rule under it. Options 4 px under the head, 40 px rows, the selected one s3 inset 6, radius 12; an 18 px t2 icon at
18 px in, the label 15 px at 48. The options' viewport ends by y 279 (not 284: at 284 the lowest row's r-12 card
would stick out of the sheet's r-72 foot corner by 2–3 px), so at most 189 px of options; past that they scroll.
The viewport shows whole rows only: the first row not wholly in view, and every row after it, are not drawn. The
TETHER group label (26 px, 11 px 600, 0.1 em, t3, 18 px in) counts as whole only together with its first option.
When rows are out of sight, the chin names the first: a pill centred, top 283, 26 high, radius 13, on #2c2c30,
13 px in, a 9 x 6 `v` in t3, 7 px, 13 px t2 text, at most 220 wide (cut with an ellipsis): "Tether options" for the
group label, else the option's own label. The wheel scrolls to it (the list's own scroll), and the chin follows.

## Quick Settings

Black page under the status bar. Four round buttons in the shoulders: 52 px circles at y 32, centres x 67, 147, 227,
307 (the design's 67.5 … 307.5 rounded down: a 52 px circle can't be centred on a half pixel), s2 (on: t1 with a
black icon), labels 12 px t2 6 px under the circle, centred in 80 px columns: Bluetooth, High Gain, Stay Online,
Touch Lock. Two tiles at y 112, 169 x 64 at x 14 and 192, radius 16, s1: Wi-Fi and Sync (a 38 px circle 12 px in,
the name 15 px 600, a 12 px t2 line). Two pill sliders x 14–361, 40 high, radius 20, s2, at y 188 (brightness) and
236 (volume): fill #e5e5ea (accent while the wheel adjusts it), an icon 12 px in, the value 13 px 600 12 px from the
right. Grab handle 36 x 4 at y 296, t3. Focus: a 2 px accent ring (round buttons: 2 px of ground, then 2 px accent).
The wheel steps top to bottom: the four buttons, Wi-Fi, Sync, brightness, volume; the page opens with Wi-Fi focused.

# Settings for the glass (2026-11-30)

Mock: design/tether-settings.html (the kit, layouts A-D, the top 24 px). Built: the head pill, B's root with the kit's
rows, and the choice sheet; numbers keep their own flat slider pages (no dial sheet yet).

## Head pill (every list page)

The header is a pill, the chin's mirror: centred, top 6, 28 high, r 14, s1, 15 px padding; the back mark (8 x 14, t2),
8 px, the title 15 px bold t1; as wide as they are, at most 236 (the title ellipsised). It reaches over the bar's strip:
the bar paints its top (glass.c glass_bar), the page its foot. Lists start 14 px into the window (screen y 38;
geometry head and set_top 14); the scroll track runs y 62-236. No position count. A toast over a list page clears to the
pill's foot (35). Theme key `list.head.pill="6"`.

## Settings: Home's Settings list (B)

Home's Settings row slides in six categories on the glass curve, the D pane following: SOUND (stock's Playback page),
LIBRARY (Playback's page again: Artists, Folders, the two Hide switches, a Cover Flow row), DISPLAY (stock's display
page: its rows, Smart Awake, Night Shift, then Appearance: Shortcut, Show Sample Rate, Enlarged Album Art), CONTROLS
(Display's Controls page), CONNECTIONS (System's page, Wireless and Network alone) and SYSTEM (Power, Date & Time,
Language, Update, Reset, About). Each pane: a 60 px s3 tile with the category's icon, its name and a line (Library: the
album count; Controls: the lock; System: the free space). A hold on Home's Cover Flow row still opens Cover Flow's page.

## Settings rows (the kit)

- Lead: a 32 px tile r 9 inside the 36 px icon box: the category's colour at 30% on black, stock's pictogram in the
  colour mixed 55% toward white (tools/ipod.py settings_tile): Sound #d9475f, Library #c9762a, Display #3d63c9,
  Controls #8a4fc4, Connections #2f86ad, System #6b7380.
- "Name: Value" labels draw the name at 16 px t1 and the value at the label's right end, 13 px t2 (t1 selected).
- Two or three plain choices draw a segmented capsule instead: 26 high, #0e0e10 in a 1 px #2c2c30 ring, 2 px in,
  segments at least 44 wide, 12 px bold; the chosen one s3 (white with black ink on the selected row). Centre steps it.
- Switches: a 40 x 24 capsule, the accent on and s3 off, its 20 px white knob at the end that says which.
- Section labels: 30 px rows, 12 px capitals t3 from x 22, 6 px over their foot; the wheel passes them. Sound: Listening,
  Resume, Level, Channels, Output; Library: Artists, Folders; Display: Appearance.
- Four or more choices (Cover Flow's Sort, Standby Limit) open the hold's sheet: headed by the row's name, the options as
  its rows, the set one ticked and selected; a pick sets it and closes the sheet.
