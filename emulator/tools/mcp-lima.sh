#!/bin/bash
# The emulator's MCP connector for an agent on a Mac (Claude Code): runs agent_mcp.py as root in the
# "q2" Lima VM, over stdin/stdout. Register it once:
#   claude mcp add q2 --scope user -- /Users/slampe/projects/q2/emulator/tools/mcp-lima.sh
# Paths are the same on the Mac and in the VM (~/projects/q2 is shared writable, ~ read-only).
HERE=$(cd "$(dirname "$0")/.." && pwd)
VM=${Q2_LIMA_VM:-q2}
SD=${Q2EMU_SD_CARD:-$(dirname "$HERE")/sdcard}
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
[ "$(limactl list --format '{{.Status}}' "$VM" 2>/dev/null)" = Running ] || limactl start --tty=false "$VM" >&2
exec limactl shell --workdir / "$VM" -- sudo Q2EMU_SD_CARD="$SD" python3 "$HERE/emulator/agent_mcp.py"
