#!/bin/bash
# Inside the q2 VM, as root: the emulator's window on a virtual display (Xvfb :1), shared over VNC on
# 127.0.0.1:5901, which Lima forwards to the Mac (macOS Screen Sharing: vnc://127.0.0.1:5901).
# Each piece is a systemd unit, so it outlives the shell that started it.
#   q2-display.sh start PASSWORD [FIRMWARE]   start what isn't running, then wait for the agent door
#   q2-display.sh stop
#   q2-display.sh status
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)   # the tether repo
DATA=$(dirname "$REPO")                     # its parent: sdcard/, builds/, stock/
GEOMETRY=${Q2_GEOMETRY:-480x960}
UNITS="q2-gui q2-vnc q2-wm q2-xvfb"
active() { systemctl is-active --quiet "$1"; }

door_alive() {   # the window's agent door answers (agent.json names its port and token)
    python3 - <<'EOF'
import json, urllib.request, sys
try:
    info = json.load(open('/root/.cache/q2emu/agent.json'))
    req = urllib.request.Request(f'http://127.0.0.1:{info["port"]}/status',
                                 headers={'Authorization': 'Bearer ' + info['token']})
    urllib.request.urlopen(req, timeout=2).read()
except Exception:
    sys.exit(1)
EOF
}

case "${1:-status}" in
start)
    PASS=$2; FW=${3:-}
    active q2-xvfb || systemd-run -q --unit q2-xvfb --collect Xvfb :1 -screen 0 "${GEOMETRY}x24" -nolisten tcp
    for _ in $(seq 50); do [ -e /tmp/.X11-unix/X1 ] && break; sleep 0.1; done
    # a window manager that gives the one window the whole display, so the VNC picture is just the player
    active q2-wm || systemd-run -q --unit q2-wm --collect --setenv DISPLAY=:1 matchbox-window-manager -use_titlebar no
    active q2-vnc || systemd-run -q --unit q2-vnc --collect x11vnc -display :1 -localhost -rfbport 5901 \
        -forever -shared -passwd "$PASS" -quiet -noxdamage
    if ! active q2-gui; then
        # an emulator the agent started without a window holds the work folder: end it first
        pkill -f 'emulator/agent_door.py' && sleep 2
        ARGS=(--agent --sd-card "$DATA/sdcard"); [ -n "$FW" ] && ARGS+=(--firmware "$FW")
        # (PATH with /bin and /sbin, as sudo gives it: the firmware's own tools are there, and systemd's
        #  default PATH leaves them out, so its scripts found no sleep and demo aborted)
        systemd-run -q --unit q2-gui --collect --setenv DISPLAY=:1 --setenv HOME=/root --setenv PYTHONUNBUFFERED=1 \
            --setenv PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
            python3 "$REPO/emulator/emulator/emulator_gui.py" "${ARGS[@]}"
    fi
    for _ in $(seq 150); do door_alive && exit 0; active q2-gui || break; sleep 0.2; done
    echo "the emulator window did not start: journalctl -u q2-gui" >&2
    journalctl -u q2-gui --no-pager -n 20 >&2
    exit 1 ;;
stop)
    systemctl stop $UNITS 2>/dev/null; exit 0 ;;
status)
    for u in $UNITS; do printf '%-8s %s\n' "$u" "$(systemctl is-active $u)"; done
    door_alive && echo "agent door: open" || echo "agent door: closed" ;;
esac
