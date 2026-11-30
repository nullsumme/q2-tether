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
- Features removed from q2-pod (streaming, card apps, themes, ...) are in tag `q2pod-base` and remote `upstream`.
