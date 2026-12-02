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

One version for firmware and app, `x.y.z` (each part 0-35), in the root `VERSION` file; the updater's code is `V010t`
for 0.1.0 (dev builds keep `V044i`). Add a line under `## Unreleased` in `CHANGELOG.md` for each change people will
notice. `dev/release.sh X.Y.Z` stamps the version into the app's manifests, runs `dev/test.sh full`, commits, tags
`vX.Y.Z` and pushes; the tag starts `.github/workflows/release.yml`, which downloads Shanling's V1.36 ZIP, builds
`update.tar` twice (must match) with every release suite, builds the universal macOS app and the portable Windows
exe, and leaves a draft release. The user publishes it. Running the workflow by hand is a dry run (artifacts only).

## Working lean

The goal is the fewest tokens and the least wall time per task.

- Subagents don't start subagents. Give one agent one narrow task and ask for a short report.
- Read big files (src/ui/core/navigation.c, src/ui/coverflow/coverflow.c, test/coverflow.py, test/patch.py) by
  `grep -n` and line ranges, never whole.
- Build once per step with `dev/build-firmware.sh`, not after every edit.
- Never run before/after test baselines: the box runs everything, and a failure there is real.
