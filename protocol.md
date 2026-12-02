# Tether link protocol, version 1

How Q2-Tether (the desktop app) and a Shanling Q2 running Tether firmware talk. Both sides build against this
file; a change to it changes both. The Q2 side is the `tether-link` helper in the firmware repo
(github.com/nullsumme/q2-tether, `firmware/src/helpers/link.c`); the desktop side is `core/src/device/` here.

## Roles

- **The desktop owns the plan.** It decides what should be on the Q2 (albums, playlists, podcast episodes).
- **The Q2 owns the facts.** It reports what is on its card that the desktop put there (the manifest), its state
  (status) and what happened on it (the journal).
- **The desktop touches only its own files.** Everything it wrote is listed in the card's manifest. Files copied by
  hand are never changed, moved or deleted; they show as "not managed".
- **Originals only.** Files go to the Q2 byte for byte as they are on the desktop.

## On the card

```
/mnt/mmc/
  Music/<Artist>/<Album>/<NN Title>.<ext>      music the desktop placed (paths chosen by the desktop, rules below)
  Podcasts/<Show>/<NNN Title>.<ext>            podcast episodes, one folder per show (the firmware's Podcasts pages)
  _explaylist_data/<Name>.m3u                  playlists, the folder stock firmware imports M3U from
  .tether/
    manifest.json                              every managed file: the truth for "what the desktop put here"
    journal.jsonl                              what happened on the Q2, one JSON event a line (mirror, see Journal)
    incoming/<sha256>.part                     uploads in progress
    commit.json                                a USB sync's pending library changes (see USB)
```

`manifest.json`:

```json
{"v": 1, "device_id": "q2-6f1c…", "generation": 42,
 "files": [{"path": "Music/Kaito Sora/Bright Lanterns/01 Lantern.m4a", "size": 31457280,
            "sha256": "9f86d0…", "kind": "music", "added": 1764335400}]}
```

`kind` is `music`, `podcast` or `playlist` (an upload's `firmware` is never in the manifest, see Firmware). `generation` goes up by one with every change; the desktop keeps the last
generation it saw and re-reads the manifest when it differs. The Q2 writes the manifest atomically (temp file, fsync,
rename).

### Paths

A path is relative to the card's root, `/` separated, UTF-8 (NFC; the Q2 checks it is well-formed UTF-8, not that it
is NFC), and must:

- start with `Music/`, `Podcasts/` or `_explaylist_data/`;
- have no empty, `.` or `..` segment, no segment starting with `.`, no backslash, no NUL;
- have each segment at most 255 bytes and the whole path at most 1024 bytes;
- avoid the characters FAT and exFAT refuse (`" * : < > ? | \` and control characters) and a trailing dot or space
  in a segment. The desktop replaces them with `_` when it builds a path; the Q2 refuses a path that still has them
  (`400 bad_path`).

The desktop builds music paths as `Music/<album artist or artist>/<album>/<NN title>.<ext>` (`NN` = the track
number, two digits; on a multi-disc album `<disc>-<NN>`, e.g. `2-03 Title`; no number prefix when the track has none),
podcast paths as `Podcasts/<show>/<NNN title>.<ext>` (`NNN` = the episode number, zero-padded to three digits, else
the publication date `YYYY-MM-DD` in UTC). Each segment is trimmed of surrounding whitespace and a leading `.` becomes
`_`. Two items that map to one path get ` (2)`, ` (3)` before the extension; paths are compared without ASCII case, as
FAT does.

A playlist is an M3U file at `_explaylist_data/<Name>.m3u`: `#EXTM3U`, then for each song `#EXTINF:<seconds>,<artist> -
<title>` and the song's absolute path on the Q2 (`/mnt/mmc/<path>`). Only songs the playlist sends to the Q2 are in it.

## Finding the Q2

1. **Broadcast:** the desktop sends a UDP datagram `TETHER?1` to `255.255.255.255:7475` (and to each interface's
   broadcast address). A Q2 with the link running answers to the sender with one datagram:
   `{"tether": 1, "device_id": "…", "name": "Pocket", "port": 7474}`.
2. **Manual:** the user can type a host or `host:port` (needed for the emulator, which is behind a forwarded port).
3. **Remembered:** a paired Q2's last address is tried first.

Port 7474 is the default; the answer carries the real one.

## Transport

HTTP/1.1 over TCP, plain (LAN only, see Security), JSON bodies (`Content-Type: application/json`), UTF-8. Every
response that is not a file has a JSON body; errors are `{"error": "<code>", "message": "<human text>"}` with these
status codes: `400 bad_request|bad_path|bad_range`, `401 unpaired|bad_signature|stale`, `403 not_managed`,
`401 bad_code`, `404 not_found`, `409 conflict|busy`, `413 too_large`, `422 hash_mismatch`, `423 pairing_locked`,
`507 no_space`, `503 card_missing|shutting_down`. `Connection: keep-alive` is supported; the Q2 serves one request at
a time (all connections share one) and keeps at most 4 connections: a fifth takes the place of the one used longest
ago, so a client reopens a kept-alive connection the Q2 closed. Limits: a request head 8 KB, a JSON body 1 MB, an
upload's request 64 MB (`413 too_large`); no chunked bodies (`Content-Length` is needed). Calls that need the card
answer `503 card_missing` while it is out or in USB mode.

## Security

The link trusts the local network enough to run unencrypted, and nothing more: every request except `hello` and the
two pairing calls is signed with a secret only the paired desktop and the Q2 hold.

### Pairing

1. `POST /v1/pair/start` `{"client_id": "<uuid>", "client_name": "Sönke's MacBook"}` → `200 {"pairing": "<id>",
   "expires_in": 120}`. The Q2 shows a six-digit code and the client's name on its screen ("Pair with Sönke's
   MacBook? 482 913") until paired, cancelled on the Q2 (Return) or expired. A new `pair/start` replaces a pairing
   still waiting.
2. The user types the code into the desktop.
3. `POST /v1/pair/finish` `{"pairing": "<id>", "client_id": "<uuid>", "code": "482913"}` → `200 {"device_id":
   "…", "token": "<64 hex: 32 random bytes>"}`. A wrong code is `401 bad_code`; after 5 wrong codes the pairing is
   dropped (`423 pairing_locked`) and a new one must start. A pairing that expired, was cancelled or replaced, or
   another client's, is `404 not_found`.

The Q2 keeps paired clients in `/mnt/data/tether/clients.json` (`[{"client_id", "name", "token", "seq",
"paired_at"}]`, at most 8: the oldest goes). "Forget" on either side removes it (`DELETE /v1/pair`, signed).

### Signed requests

Headers on every other request:

- `X-Tether-Client: <client_id>`
- `X-Tether-Seq: <n>`, a decimal counter the client raises by at least 1 with every request (it starts at 1; the Q2
  stores the last one it accepted and refuses any not greater: `401 stale`, its body carries `"seq": <last>` so the
  client can resume after a crash);
- `X-Tether-Sig: <hex>` = `HMAC-SHA256(token, METHOD "\n" PATH_AND_QUERY "\n" SEQ "\n" BODY_SHA256_HEX)`, where
  `BODY_SHA256_HEX` is the SHA-256 of the request body (of the empty string for none). For a file upload the body
  hash is the hash of the bytes in this request. The HMAC key is the token as text (its 64 hex characters' bytes, not
  the 32 bytes they spell); `PATH_AND_QUERY` is the request line's target exactly as sent (percent-escapes and all);
  `SEQ` is the header's decimal text; the hex is lowercase (the Q2 takes either case).
- `GET /v1/hello` may carry these headers: `paired` is then true for a valid signature (the seq isn't required to be
  new there).

A client sends its signed requests one at a time, each after the last one's answer: seqs that rise but arrive out of
order over two connections would be refused as `stale`.

## Calls

All paths are under `/v1`. "Signed" calls need the headers above.

### `GET /v1/hello` (open)

```json
{"tether": 1, "device_id": "q2-6f1c…", "name": "Pocket", "model": "Shanling Q2",
 "firmware": "Tether 0.1.0 dev 44", "version": "V044i", "features": ["firmware"], "paired": false}
```
`paired` is true when the request carries a valid signature. `version` is the installed firmware's updater identity
(the second line of its `firmware_v20.info`, see Firmware). `features` lists optional calls this Q2 has; `firmware` is
the only one so far. Either may be missing on an older Q2 (no Firmware section then).

### `GET /v1/status` (signed)

```json
{"battery": 58, "charging": true, "card": {"present": true, "total": 63999836160, "free": 40421474304,
 "managed": 22548578304}, "playing": false, "link": {"via": "wifi", "idle_off_in": 290},
 "manifest_generation": 42, "journal_last": 117}
```

### `GET /v1/manifest` (signed)

The manifest as in On the card. `?if_generation=42` answers `304` with no body when unchanged.

### Uploading a file (signed)

Uploads are resumable and land only when their hash matches.

1. `POST /v1/uploads` `{"path": "Music/…/01 Lantern.m4a", "size": 31457280, "sha256": "9f86d0…", "kind": "music"}`
   → `200 {"upload": "<sha256>", "offset": 0}`. If a part for that hash exists, `offset` is how much of it the Q2 has.
   Refused: `507 no_space` (size more than free space less 64 MB), `409 conflict` (the path exists and is not
   managed: the desktop must pick another path; FAT's case folding counts), `400 bad_path`. An optional
   `"progress": {"item": 3, "of": 12}` (this file's place in the sync, the sync's file count) is what the Q2 shows
   ("Syncing · 3 of 12"); without it the Q2 counts the files it received. The Q2 remembers the last 8 uploads
   started; a `PUT` for another (the helper restarted since) is `404 not_found`, and the desktop starts it again.
2. `PUT /v1/uploads/<sha256>` with `Content-Range: bytes <offset>-<end>/<size>` and the bytes. The Q2 appends to
   `.tether/incoming/<sha256>.part` and fsyncs every 4 MB and at the end of the request. A range not starting at the
   part's length is `400 bad_range` with `{"offset": <part length>}`. Chunks may be any size; the desktop sends 8 MB.
   A request that leaves the part short of `size` answers `200 {"offset": <part length>}`. A broken connection
   keeps the bytes that arrived; a body whose signature is wrong is cut off the part again.
   When `offset` is already `size` (an earlier request ended after the last byte, or the file is empty), the
   desktop finishes it with an empty `PUT` carrying `Content-Range: bytes */<size>`.
3. When the part reaches `size`, the Q2 hashes it. A mismatch deletes the part: `422 hash_mismatch`. A match moves it
   to its path (creating folders; replacing a managed file at that path), adds it to the manifest and answers
   `201 {"path": "…", "generation": 43}`.

`DELETE /v1/uploads/<sha256>` drops a part. Parts untouched for 7 days are deleted by the Q2.

### `DELETE /v1/files?path=<urlencoded path>` (signed)

Deletes a managed file and removes it from the manifest; empty folders it leaves under `Music/` and `Podcasts/` go
too. `403 not_managed` for a file the desktop didn't place. Answers `200 {"generation": 44}`.

### `POST /v1/commit` (signed)

```json
{"added": ["Music/…/01 Lantern.m4a"], "removed": ["Music/…/old.flac"]}
```
Tells the Q2 that a batch is complete: it adds the added files to its Library and drops the removed ones, without a
full scan, then answers `200 {"library": "updated"}`. The desktop calls it once at the end of a sync. A commit while
the Q2's Library is busy (a scan running) is `409 busy`; retry after `Retry-After` seconds. The Q2 changes its
Library only while nothing plays and no Library page is open, so when it couldn't within 20 s it answers
`202 {"library": "pending"}` and applies the commit (kept over a restart, joined with any later one) as soon as it
can: the desktop treats that as done. A path that isn't one is `400 bad_path` and nothing is kept. On the Q2 an
added file's folder is scanned (stock's folder scan, which stops playback); then each added playlist (a `.m3u`
directly in `_explaylist_data/`, its name less `.m3u` at most 63 bytes) is imported as stock's Import Playlists does,
replacing the Q2's playlist of the same name, and each removed one's playlist (by that name) is deleted.

### Journal (signed)

What happened on the Q2 since the desktop last looked. Events have increasing `seq` numbers; the Q2 keeps them until
the desktop acknowledges them (and at most 10,000: the oldest go).

`GET /v1/journal?after=<seq>` (events past `after` and past the acknowledged ones, at most 1,000; `last` is the
newest seq the Q2 has, so a desktop whose last event is older asks again after it) →

```json
{"events": [
  {"seq": 118, "at": 1764330000, "type": "played", "path": "Podcasts/The Long Interview/040 A Year of Field Notes.mp3"},
  {"seq": 119, "at": 1764330100, "type": "position", "path": "Podcasts/…/041 Building Quiet Machines.mp3", "seconds": 2172},
  {"seq": 120, "at": 1764330200, "type": "favourite", "path": "Music/Kaito Sora/Bright Lanterns/01 Lantern.m4a", "on": true},
  {"seq": 121, "at": 1764330300, "type": "remove_request", "path": "Music/Kaito Sora/Paper Satellites/"},
  {"seq": 122, "at": 1764330400, "type": "keep_request", "path": "Music/Kaito Sora/Bright Lanterns/"},
  {"seq": 123, "at": 1764330500, "type": "plays", "path": "Music/…/02 Breakwater.m4a", "count": 3}
], "last": 123}
```

- `played`: a track reached its end (or within its last 30 s) or the user marked an episode played.
- `position`: where a podcast episode or audiobook stopped (seconds). The latest per path wins.
- `favourite`: a heart turned on or off.
- `remove_request`, `keep_request`: the Q2's options sheet asked for an item (a file, or a folder ending in `/`) to
  leave at the next sync, or to stay after all. Only managed items offer them: a song its file, a folder itself, an
  album its folder when all its songs are in one; a folder is managed when a managed file is under it (below the
  top folders: `Music/<Artist>/` and `Music/<Artist>/<Album>/`, never `Music/` itself).
- `plays`: play counts since the last report, for the desktop's own counts (the Q2 reports each listen, `count` 1).

Events are only for managed files (the manifest's), as the Q2 last listed it (at an upload, a delete, a link start
and the card's return from USB storage).

`POST /v1/journal/ack` `{"upto": 123}` lets the Q2 forget events up to that seq (`200 {}`; a lower `upto` than one
given before changes nothing). The Q2 also mirrors unacknowledged events into `.tether/journal.jsonl` on the card,
so a USB sync can read them.

### Firmware (signed; `features` has `firmware`)

The desktop installs a firmware on the Q2 the way the Q2 installs one from its card: it puts the firmware's
`update.tar` at the card's root and starts stock's TF card update, which checks the battery, asks on the Q2's screen
and flashes. The Q2's own recovery system (separate from the firmware being replaced) does the flashing, as for any
card update.

An `update.tar` is a tar of exactly `firmware_v20.info`, `recovery-update/`, `recovery-update/xImage` and
`recovery-update/rootfs.squashfs`. `firmware_v20.info` is `Shanling Q2`, the version (5 characters, e.g. `V044i`,
or Shanling's `V1.36`), then `<md5>  recovery-update/xImage` and `<md5>  recovery-update/rootfs.squashfs`, a line
each. Stock's updater refuses a version equal to the installed one (`hello`'s `version`). The desktop checks all of
this (the members, the model, both MD5s, the version) before it uploads.

1. Upload it as any file (Uploading a file) with `"path": "update.tar", "kind": "firmware"`: that path takes only that
   kind and that kind only that path. Room is the size twice (stock unpacks it beside itself) and 64 MB more, else
   `507 no_space`. When the hash matches, the part replaces the card's `update.tar` (whatever was there); the
   manifest doesn't change, and the answer is `201 {"path": "update.tar", "generation": <unchanged>}`.
2. `POST /v1/firmware/install` `{"sha256": "<the tar's>"}`. The Q2 reads the card's `update.tar` back and checks its
   hash, its first member (`firmware_v20.info`, model `Shanling Q2`) and its version, then answers
   `202 {"install": "asked"}` and shows its System Update page with stock's confirmation (once its screen is on:
   a Q2 whose screen is off shows it when the user wakes it; the link stays up meanwhile). Refused: `404 not_found`
   (no `update.tar`, or another hash: upload it again), `422 bad_firmware` (not a Q2 update), `409 same_version`,
   `409 battery_low` (under 16 % and not charging), `409 busy` (a library scan runs or a commit is being applied;
   `Retry-After`), `503 card_missing`.
3. On the Q2's OK the Q2 restarts into its recovery system, flashes (a few minutes) and starts the new firmware: the
   link is gone meanwhile. The desktop tells the user to leave the Q2 alone until it restarts, then waits for it to
   answer `hello` again (the user turns Sync on) and compares `version`. A firmware without the link (Shanling's)
   never answers again; the desktop says so before it installs one.

`GET /v1/firmware` → `{"version": "V044i", "card": {"size": 53346816, "sha256": "…", "version": "V045i"},
"install": "asked"}`: `card` is the card's `update.tar` as the last upload or install call found it (`null` when
there is none, or it changed since); `install` is `none`, `asked` (the confirmation is up or about to be, or
the Q2 flashes) or `declined` (the user said Cancel, or the
Q2's own checks refused, e.g. its battery). Desktops poll it every 2 s while they wait for the OK.

### `DELETE /v1/pair` (signed)

Forgets the calling client.

## When the link runs

The helper runs only while it is wanted, to spare the battery:

- **Sync on** (the Sync tile in Quick Settings, or the Tether page): Wi-Fi comes up and the link runs until switched
  off, or 5 minutes after the last request.
- **Auto sync**: while the Q2 charges on a Wi-Fi network where it has paired desktops, it brings up the link for 10
  minutes once an hour (10 minutes after its start or its last request, so a sync that runs keeps it up). The desktop
  syncs whenever a paired Q2 answers. A network is one where a paired desktop paired or made a signed call, known by
  its gateway's hardware address. Auto sync never turns on Wi-Fi the user switched off, and once the user stops an
  auto sync on the Q2 (the Sync tile) it waits until the Q2 has been off the charger.

While a sync runs, the Q2 shows its progress in the status bar and on the Tether page ("Syncing · 3 of 12").

## USB

When the Q2 is plugged in as a USB drive, the desktop does the same sync on the mounted card itself, following the
same rules. A card is a Q2's when it holds `.tether/manifest.json`: the Q2 writes one (no files, its `device_id`) at
start-up and whenever the card is mounted again (after USB storage) on a card that has none, and rewrites its
`device_id` when it no longer matches, keeping its files and raising `generation`. A Q2 whose data was wiped (a reset)
has a new `device_id` and no paired desktops: it is paired again, and its card's managed files stay in the manifest.
A firmware goes on a mounted card as `update.tar` at its root (checked as in Firmware); the user then ejects the drive
and picks System Update → TF card update on the Q2. A mounted card without a manifest is refused ("Connect Pocket over Wi-Fi once, or update its firmware").

- it reads and writes `.tether/manifest.json` (raising `generation`), writes files under their paths (to a temp name
  then renamed), and deletes only managed files;
- it reads `.tether/journal.jsonl` and, after taking the events, writes `{"acked": <seq>}` to
  `.tether/journal-ack.json`;
- instead of `POST /v1/commit`, it writes `.tether/commit.json` (`{"added": [...], "removed": [...]}`). When the
  drive is ejected the Q2 applies it as a commit and deletes the file (one that isn't valid is deleted unapplied).
  If a `commit.json` is already there (the Q2 hasn't seen the card since), the desktop merges its lists into it.
  On the card's return the Q2 also takes `journal-ack.json` (it leaves the file) and reads the manifest again.

## Versioning

The firmware (`firmware/VERSION`, tags `fw-vX.Y.Z`) and the app (`companion/VERSION`, tags `app-vX.Y.Z`) have version
numbers of their own and are released apart (`dev/release.sh`). Whether they work together is this protocol's
version alone, never theirs: `hello` carries it as `"tether": 1`.

- The firmware speaks one version. The app speaks a range, `PROTOCOL_OLDEST` to `PROTOCOL_VERSION`
  (`companion/core/src/device/types.rs`). A desktop that meets a higher number than its range says "Update
  Q2-Tether"; a lower one, "Update the Q2's firmware".
- Additions that old peers can ignore keep the version: a new field or event type, or a new call the Q2 names in
  `hello`'s `features` (the desktop uses a call only when the Q2 lists it). Either side then ships alone, in any order.
- Anything else (a call or field removed, renamed or changed in meaning) is the next version. The app ships first,
  speaking both, then the firmware.
- `hello`, pairing, uploading a file and the Firmware calls never change, in any version: any desktop can always put
  a matching firmware on any Q2.

The Q2 also updates itself (System Update's Software Update, `firmware/src/ui/system/update.c`) from the update
channels: the `updates` prerelease holds `firmware-stable.json` (the newest published `fw-v` release) and
`firmware-dev.json` (the newest build of main), written by `.github/workflows/channels.yml` with
`dev/channel-manifest.py`. Each is `{"channel", "version", "code", "build", "url", "size", "sha256", "tether"}`, all
strings: `version` is what the Q2 shows (`0.1.0`, `0.1.0 dev 3801`), `code` the updater identity (`V010t`, or
`V2XKd` for the Development channel, whose builds end in `d`), `build` main's commit count, which orders builds within
a channel. A local `dev/build-firmware.sh` build ends in `i`.
