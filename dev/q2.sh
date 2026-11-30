#!/bin/bash
# The Q2 emulator's window, on this Mac. It runs in the q2 Lima VM; you see it in Screen Sharing.
#   dev/q2.sh                   start it (if it isn't running) and show it
#   dev/q2.sh path/update.tar   the same, loading that firmware when it starts
#   dev/q2.sh stop              close it
#   dev/q2.sh status
# Claude Code (the q2 MCP server) drives this same window: start either one first.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=$(dirname "$(dirname "$HERE")")   # the repo's parent: .vnc-pass, sdcard/, builds/
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
PASSFILE=$DATA/.vnc-pass
[ -s "$PASSFILE" ] || { (umask 077; openssl rand -hex 4 > "$PASSFILE"); }   # VNC uses 8 characters
PASS=$(cat "$PASSFILE")
vm() { limactl shell --workdir / q2 -- sudo bash "$HERE/lima/q2-display.sh" "$@"; }
[ "$(limactl list --format '{{.Status}}' q2 2>/dev/null)" = Running ] || limactl start --tty=false q2 >&2

case "${1:-}" in
stop)   vm stop ;;
status) vm status ;;
--no-show) vm start "$PASS" >&2 ;;   # (the MCP launcher: start, don't show)
*)
    FW=${1:-}; [ -n "$FW" ] && FW=$(cd "$(dirname "$FW")" && pwd)/$(basename "$FW")
    vm start "$PASS" "$FW"
    # (Lima forwards the VM's 127.0.0.1:5901 to this Mac a moment after it opens)
    for _ in $(seq 40); do nc -z 127.0.0.1 5901 2>/dev/null && break; sleep 0.25; done
    open "vnc://:$PASS@127.0.0.1:5901" ;;
esac
