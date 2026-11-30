#!/bin/bash
# The emulator's MCP connector for an agent on a Mac (Claude Code): runs agent_mcp.py as root in the
# "q2" Lima VM, over stdin/stdout. Register it once:
#   claude mcp add q2 --scope user -- /Users/slampe/projects/q2/tether/emulator/tools/mcp-lima.sh
# Paths are the same on the Mac and in the VM (~/projects/q2 is shared writable, ~ read-only).
# The repo is ~/projects/q2/tether; its data folders (sdcard/, builds/) sit beside it in ~/projects/q2.
HERE=$(cd "$(dirname "$0")/.." && pwd)
VM=${Q2_LIMA_VM:-q2}
REPO=$(dirname "$HERE")
SD=${Q2EMU_SD_CARD:-$(dirname "$REPO")/sdcard}
Q2SH=$REPO/dev/q2.sh
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
[ "$(limactl list --format '{{.Status}}' "$VM" 2>/dev/null)" = Running ] || limactl start --tty=false "$VM" >&2
CONNECTOR=(limactl shell --workdir / "$VM" -- sudo Q2EMU_SD_CARD="$SD" python3 "$HERE/emulator/agent_mcp.py")
# With dev/q2.sh (the window on a virtual display, seen in Screen Sharing): before each tool call the
# window is started if needed and shown, so the person always sees what the agent does. Without it,
# agent_mcp.py starts an emulator with no window, as before.
[ -x "$Q2SH" ] && exec python3 "$HERE/tools/mcp-lima-proxy.py" "$Q2SH" "${CONNECTOR[@]}"
exec "${CONNECTOR[@]}"
