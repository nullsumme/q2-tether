# Tether

Firmware for the Shanling Q2, and the homelab hub that decides what is on it. Built on
[q2-pod](https://github.com/DiamondBond/q2-pod), whose history `firmware/` carries.

| Folder      | What                                                                                   |
| ----------- | -------------------------------------------------------------------------------------- |
| `firmware/` | The Q2 image: C and MIPS patches into Shanling's V1.36, their build tool and tests       |

## Firmware layout

`firmware/src/` is sorted by the binary each file ends up in, then by feature:

| Folder                  | Ends up in                                                         |
| ----------------------- | ------------------------------------------------------------------ |
| `src/ui/<feature>/`     | The payload inside stock's UI program, `demo`                      |
| `src/player/`           | The payload inside stock's player, `hciplayer`                     |
| `src/common/`           | Both payloads: the EQ core and the shared header `peq.h`           |
| `src/helpers/`          | Programs of their own: `q2boot`, `q2video`, `q2remote`             |
| `src/patches/<binary>/` | MIPS assembly patched into other stock binaries                    |
| `src/rootfs/`           | Files copied into the image as they are                            |

`firmware/stock/` holds what is known about Shanling's V1.36, none of it our code: `demo`'s offsets and
types, and the maps of stock code we name. `firmware/tools/layout.py` is the one place that knows these
paths. C includes another folder's header from `src/` (`#include "ui/core/navigation.h"`), a header in its
own folder by its name, and stock's from `firmware/` (`#include "stock/demo/offsets.inc"`).

## Build

Needs Shanling's `Q2 Firmware V1.36.zip` and the tools in
[firmware/docs/building.md](firmware/docs/building.md):

```sh
cd firmware
python3 tools/build.py 'Q2 Firmware V1.36.zip' --out /tmp/q2-dev --dev
```

## Upstream

The remote `upstream` is q2-pod. Its commits touch `patch/` and `tools/` at its root, which are spread over
`firmware/src/`, `firmware/stock/` and `firmware/tools/` here, so a fix from it is ported by hand. Git follows
every file through the moves, so `git log --follow` and `git blame` show q2-pod's history of each.

## Licence

`firmware/` is GPL-3.0, as q2-pod: [firmware/LICENSE](firmware/LICENSE).
