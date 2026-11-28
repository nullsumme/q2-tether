# Tether link protocol, version 1

How Tether Companion (the desktop app) and a Shanling Q2 running Tether firmware talk. Both sides build against this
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

`kind` is `music`, `podcast` or `playlist`. `generation` goes up by one with every change; the desktop keeps the last
generation it saw and re-reads the manifest when it differs. The Q2 writes the manifest atomically (temp file, fsync,
rename).

### Paths

A path is relative to the card's root, `/` separated, UTF-8 (NFC), and must:

- start with `Music/`, `Podcasts/` or `_explaylist_data/`;
- have no empty, `.` or `..` segment, no segment starting with `.`, no backslash, no NUL;
- have each segment at most 255 bytes and the whole path at most 1024 bytes;
- avoid the characters FAT and exFAT refuse (`" * : < > ? | \` and control characters) and a trailing dot or space
  in a segment. The desktop replaces them with `_` when it builds a path; the Q2 refuses a path that still has them
  (`400 bad_path`).

The desktop builds music paths as `Music/<album artist or artist>/<album>/<NN title>.<ext>` (`NN` = track number,
two digits, `disc-NN` for multi-disc albums), podcast paths as `Podcasts/<show>/<NNN title>.<ext>` (`NNN` = the
episode number, else the publication date `YYYY-MM-DD`). Two items that map to one path get ` (2)`, ` (3)` before the
extension.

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
`404 not_found`, `409 conflict|busy`, `413 too_large`, `422 hash_mismatch`, `423 pairing_locked`,
`507 no_space`, `503 card_missing|shutting_down`. `Connection: keep-alive` is supported; the Q2 serves one request at
a time per connection and at most 4 connections.

## Security

The link trusts the local network enough to run unencrypted, and nothing more: every request except `hello` and the
two pairing calls is signed with a secret only the paired desktop and the Q2 hold.

### Pairing

1. `POST /v1/pair/start` `{"client_id": "<uuid>", "client_name": "Sönke's MacBook"}` → `200 {"pairing": "<id>",
   "expires_in": 120}`. The Q2 shows a six-digit code and the client's name on its screen ("Pair with Sönke's
   MacBook? 482 913") until paired, cancelled on the Q2 (Return) or expired.
2. The user types the code into the desktop.
3. `POST /v1/pair/finish` `{"pairing": "<id>", "client_id": "<uuid>", "code": "482913"}` → `200 {"device_id":
   "…", "token": "<64 hex: 32 random bytes>"}`. A wrong code is `401 bad_code`; after 5 wrong codes the pairing is
   dropped (`423 pairing_locked`) and a new one must start.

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
  hash is the hash of the bytes in this request.

## Calls

All paths are under `/v1`. "Signed" calls need the headers above.

### `GET /v1/hello` (open)

```json
{"tether": 1, "device_id": "q2-6f1c…", "name": "Pocket", "model": "Shanling Q2",
 "firmware": "Tether 0.4 (V043i)", "paired": false}
```
`paired` is true when the request carries a valid signature.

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
   managed: the desktop must pick another path), `400 bad_path`.
2. `PUT /v1/uploads/<sha256>` with `Content-Range: bytes <offset>-<end>/<size>` and the bytes. The Q2 appends to
   `.tether/incoming/<sha256>.part` and fsyncs every 4 MB and at the end of the request. A range not starting at the
   part's length is `400 bad_range` with `{"offset": <part length>}`. Chunks may be any size; the desktop sends 8 MB.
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
the Q2's Library is busy (a scan running) is `409 busy`; retry after `Retry-After` seconds.

### Journal (signed)

What happened on the Q2 since the desktop last looked. Events have increasing `seq` numbers; the Q2 keeps them until
the desktop acknowledges them (and at most 10,000: the oldest go).

`GET /v1/journal?after=<seq>` →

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
  leave at the next sync, or to stay after all. Only managed items offer them.
- `plays`: play counts since the last report, for the desktop's own counts.

`POST /v1/journal/ack` `{"upto": 123}` lets the Q2 forget events up to that seq. The Q2 also mirrors unacknowledged
events into `.tether/journal.jsonl` on the card, so a USB sync can read them.

### `DELETE /v1/pair` (signed)

Forgets the calling client.

## When the link runs

The helper runs only while it is wanted, to spare the battery:

- **Sync on** (the Sync tile in Quick Settings, or the Tether page): Wi-Fi comes up and the link runs until switched
  off, or 5 minutes after the last request.
- **Auto sync**: while the Q2 charges on a Wi-Fi network where it has paired desktops, it brings up the link for 10
  minutes once an hour. The desktop syncs whenever a paired Q2 answers.

While a sync runs, the Q2 shows its progress in the status bar and on the Tether page ("Syncing · 3 of 12").

## USB

When the Q2 is plugged in as a USB drive, the desktop does the same sync on the mounted card itself, following the
same rules:

- it reads and writes `.tether/manifest.json` (raising `generation`), writes files under their paths (to a temp name
  then renamed), and deletes only managed files;
- it reads `.tether/journal.jsonl` and, after taking the events, writes `{"acked": <seq>}` to
  `.tether/journal-ack.json`;
- instead of `POST /v1/commit`, it writes `.tether/commit.json` (`{"added": [...], "removed": [...]}`). When the
  drive is ejected the Q2 applies it as a commit and deletes the file.

## Versioning

`hello` carries `"tether": 1`. A desktop that meets a higher number it doesn't know says "Update Tether Companion";
a lower one, "Update the Q2's firmware". Additions that old peers can ignore (new fields, new event types) keep
version 1; anything else is version 2.
