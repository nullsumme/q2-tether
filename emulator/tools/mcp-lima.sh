#!/bin/bash
# The emulator's MCP connector for an agent on a Mac (Claude Code): runs agent_mcp.py as root in the
# "q2" Lima VM, over stdin/stdout. Register it once:
#   claude mcp add q2 --scope user -- /Users/slampe/projects/q2/emulator/tools/mcp-lima.sh
# Paths are the same on the Mac and in the VM (~/projects/q2 is shared writable, ~ read-only).
HERE=$(cd "$(dirname "$0")/.." && pwd)
VM=${Q2_LIMA_VM:-q2}
SD=${Q2EMU_SD_CARD:-$(dirname "$HERE")/sdcard}
Q2SH=$(dirname "$HERE")/q2.sh
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
[ "$(limactl list --format '{{.Status}}' "$VM" 2>/dev/null)" = Running ] || limactl start --tty=false "$VM" >&2
CONNECTOR=(limactl shell --workdir / "$VM" -- sudo Q2EMU_SD_CARD="$SD" python3 "$HERE/emulator/agent_mcp.py")
# With ../q2.sh (the window on a virtual display, seen in Screen Sharing): before each tool call the
# window is started if needed and shown, so the person always sees what the agent does. Without it,
# agent_mcp.py starts an emulator with no window, as before.
[ -x "$Q2SH" ] && exec python3 "$HERE/tools/mcp-lima-proxy.py" "$Q2SH" "${CONNECTOR[@]}"
exec "${CONNECTOR[@]}"
