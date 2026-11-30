# Tether

Firmware for the Shanling Q2 and the desktop app that manages its music.

| Folder       | What                                                                                  |
| ------------ | ------------------------------------------------------------------------------------- |
| `firmware/`  | The Q2 image: C and MIPS patches into Shanling's V1.36 firmware, its build and tests  |
| `companion/` | The desktop app (Tauri: Rust core, Svelte UI) that syncs music and podcasts to the Q2 |
| `emulator/`  | The Q2 emulator: runs the real firmware under QEMU, in a Linux VM on macOS            |
| `design/`    | HTML mocks and the screen spec for the firmware and the companion                     |
| `dev/`       | The Lima VM, the emulator window and the firmware build                               |
| `protocol.md`| The link between the companion and the Q2                                             |

## Build

```sh
dev/build-firmware.sh          # -> ../builds/tether-dev/update.tar (needs ../stock/Q2 Firmware V1.36.zip)
dev/q2.sh ../builds/tether-dev/update.tar   # the emulator, in Screen Sharing
cd companion && cargo test --workspace && (cd app && npm ci && npm run tauri dev)
```

## Origins

`firmware/` is built on [DiamondBond/q2-pod](https://github.com/DiamondBond/q2-pod) (remote `upstream`, tag
`q2pod-base` is the last state with all of its features). `emulator/` is built on
[lampsonlnguyen/q2-emulation](https://github.com/lampsonlnguyen/q2-emulation). Both are GPL-3.0, and so is
this repository: [LICENSE](LICENSE).
