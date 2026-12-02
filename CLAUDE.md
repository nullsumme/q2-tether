# Tether

Shanling Q2 firmware (`firmware/`), its desktop companion (`companion/`) and the Q2 emulator (`emulator/`),
which runs in the `q2` Lima VM (`dev/lima/`). Data that isn't code sits beside the repo in `~/projects/q2/`:
`stock/` (Shanling's V1.36 ZIP), `builds/`, `sdcard/` (the emulated card), `captures/`.

## Testing in the emulator

- Use the `q2` MCP tools (`status`, `load_firmware`, `screenshot`, `tap`, `wheel`, `key`, ...) to try
  anything on the player. Each call opens the emulator window in Screen Sharing for the user if it
  isn't shown yet, so they watch what you do.
- Never run the emulator another way (no `q2emu.py --script`, no `agent_door.py`, no headless runs over
  `limactl shell`): the user wants to see every run.
- Build first with `dev/build-firmware.sh` (writes `~/projects/q2/builds/tether-dev/update.tar`), then
  `load_firmware /Users/slampe/projects/q2/builds/tether-dev/update.tar`.
- Real Q2 (`firmware/tools/q2remote.py`, Q2_HOST=192.168.178.57, key `firmware/q2remote.key`): `q2remote.py flash
  UPDATE.TAR` checks, copies and flashes it and waits for the reboot, no menus. Flash only when the user asks.
- Features removed from q2-pod (streaming, card apps, themes, ...) are in tag `q2pod-base` and remote `upstream`.

## Running tests

Tests run on the x86-64 test box `q2-test` (Proxmox CT 101, set up by `dev/testbox/provision.sh`), never on the
Lima VM: test/fw's x86-64 stand-ins and the `-m32` host suites only run on x86. `dev/test.sh` copies the working tree
there, nothing needs committing. Run the smallest tier that covers the change:

- `dev/test.sh`: while working, only the tests for what changed since origin/main (a minute or two).
- `dev/test.sh push`: before pushing, all of test/fw and test/unit, mypy, formatting, tidy on the changed C.
- `dev/test.sh full`: before flashing a real Q2, everything, with sanitizers and the coverage floors (about 10 min).
- `dev/test.sh run CMD`: one command on the box, e.g. `run python3 -m pytest test/fw/test_peq.py -q`.

GitHub Actions run free (public repo): Firmware tests, Unit tests and Companion on pushes and pull requests, Mutation tests
nightly (from scratch on Sundays), Release on a tag. dev/test.sh on the box stays the fast loop.

## Releasing

Firmware and app are released apart, each with its own `x.y.z` (firmware parts 0-35): `firmware/VERSION` +
`firmware/CHANGELOG.md`, `companion/VERSION` + `companion/CHANGELOG.md`. Whether they work together is only the link
protocol's number (protocol.md, Versioning): add calls behind `features`, bump `tether` only for breaking changes (app
first). Add a line under `## Unreleased` in the part's changelog for each change people will notice.
`dev/release.sh firmware X.Y.Z` (runs `dev/test.sh full`, tags `fw-vX.Y.Z`) or `dev/release.sh app X.Y.Z` (cargo
tests, tags `app-vX.Y.Z`) stamps, commits, tags and pushes; `.github/workflows/release.yml` builds that part (firmware:
update.tar twice, must match, every release suite) and leaves a draft. Publishing it (`gh release edit TAG
--draft=false`, only with the user's go-ahead) makes `channels.yml` copy its firmware.json/app.json to the `updates`
prerelease as the Stable channel. Every push to main builds the Development channel (`dev` prerelease, `-dev.json`)
for what it changed. Updater codes: `V010t` stable, `V2XKd` Development (main's commit count), `V05Qi` local builds.

## Working lean

The goal is the fewest tokens and the least wall time per task.

- Subagents don't start subagents. Give one agent one narrow task and ask for a short report.
- Read big files (src/ui/core/navigation.c, src/ui/coverflow/coverflow.c, test/coverflow.py, test/patch.py) by
  `grep -n` and line ranges, never whole.
- Build once per step with `dev/build-firmware.sh`, not after every edit.
- Never run before/after test baselines: the box runs everything, and a failure there is real.
