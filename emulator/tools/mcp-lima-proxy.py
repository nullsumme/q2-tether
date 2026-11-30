#!/usr/bin/env python3
"""Between Claude Code (on the Mac) and agent_mcp.py (in the q2 Lima VM): passes the MCP messages through
unchanged, and before each tool call makes sure the emulator's window is running and shown in Screen
Sharing (dev/q2.sh), so whatever the agent does, the person sees it.

Not at the session's start: Claude Code starts its MCP servers with every session, and a window should
only appear when the agent actually uses the player.

  mcp-lima-proxy.py Q2SH COMMAND...      COMMAND is the connector (limactl shell ... agent_mcp.py)"""
import json
import subprocess
import sys
import threading
import time

VNC_PORT = 5901


def shown():
    """Whether Screen Sharing is connected to the emulator's display."""
    try:
        out = subprocess.run(['lsof', '-nP', f'-iTCP:{VNC_PORT}', '-sTCP:ESTABLISHED'],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(line.startswith('Screen') and f'->127.0.0.1:{VNC_PORT}' in line for line in out.splitlines())


def show(q2sh):
    """Start the window if it isn't running, and open it in Screen Sharing (dev/q2.sh does both)."""
    if shown():
        return
    try:
        subprocess.run([q2sh], stdin=subprocess.DEVNULL, stdout=sys.stderr, stderr=sys.stderr, timeout=180)
    except (OSError, subprocess.SubprocessError) as e:
        print(f'mcp-lima-proxy: could not show the emulator: {e}', file=sys.stderr, flush=True)
        return
    # Screen Sharing connects a moment after it opens: wait for it, or the next call opens a second window
    for _ in range(40):
        if shown():
            return
        time.sleep(0.25)


def main():
    q2sh, command = sys.argv[1], sys.argv[2:]
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)

    def answers():  # the connector's replies, back to Claude Code as they come
        for line in child.stdout:
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()

    out = threading.Thread(target=answers, daemon=True)
    out.start()
    for line in sys.stdin.buffer:
        try:
            if json.loads(line).get('method') == 'tools/call':
                show(q2sh)
        except (ValueError, AttributeError):
            pass
        try:
            child.stdin.write(line)
            child.stdin.flush()
        except BrokenPipeError:
            break
    try:
        child.stdin.close()
    except OSError:
        pass
    child.wait()
    out.join(timeout=5)
    sys.exit(child.returncode)


if __name__ == '__main__':
    main()
