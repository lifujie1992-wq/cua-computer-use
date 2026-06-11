# cua-computer-use

`cua-computer-use` is an independent, Codex-style Computer Use facade for macOS.

It does not copy or bundle Codex's private Computer Use plugin. Instead, it exposes a similar public tool surface over the local `cua-driver` binary:

- `list_apps`
- `list_windows`
- `launch_app`
- `get_app_state`
- `perform_secondary_action`
- `type_text`
- `set_value`
- `get_agent_cursor_state`
- `set_agent_cursor_enabled`
- `set_agent_cursor_style`
- `set_agent_cursor_motion`

The server speaks MCP over stdio, so Hermes, Claude Desktop, Codex, OpenCode, or your own agent can use it as a normal MCP server.

## Requirements

- macOS
- `cua-driver` installed
- macOS Accessibility permission
- macOS Screen Recording permission for screenshots

On this machine, `cua-driver` is already installed at:

```bash
~/.local/bin/cua-driver
```

## Quick Check

```bash
cd ~/cua-computer-use
PYTHONPATH=src python3 -m cua_computer_use.cli --cua-driver ~/.local/bin/cua-driver list-apps
```

Run the MCP server:

```bash
cd ~/cua-computer-use
PYTHONPATH=src python3 -m cua_computer_use.mcp_server --cua-driver ~/.local/bin/cua-driver
```

## MCP Config

Generic MCP config:

```json
{
  "mcpServers": {
    "cua-computer-use": {
      "command": "python3",
      "args": [
        "-m",
        "cua_computer_use.mcp_server",
        "--cua-driver",
        "~/.local/bin/cua-driver"
      ],
      "env": {
        "PYTHONPATH": "~/cua-computer-use/src"
      }
    }
  }
}
```

For Hermes, add the MCP server under `mcp_servers`:

```yaml
mcp_servers:
  cua-computer-use:
    command: python3
    args:
      - -m
      - cua_computer_use.mcp_server
      - --cua-driver
      - ~/.local/bin/cua-driver
    env:
      PYTHONPATH: ~/cua-computer-use/src
```

Then enable or inherit the MCP toolset from the target Hermes profile.

## Visual Cursor

`cua-driver` has a Codex-like visual agent cursor. It only renders while the `cua-driver` daemon/MCP process has an AppKit run loop. One-shot shell calls can operate correctly but may not show the cursor.

Check whether the daemon is running:

```bash
~/.local/bin/cua-driver status
```

Check cursor state:

```bash
cd ~/cua-computer-use
PYTHONPATH=src python3 -m cua_computer_use.cli --cua-driver ~/.local/bin/cua-driver cursor-state
```

Enable it:

```bash
cd ~/cua-computer-use
PYTHONPATH=src python3 -m cua_computer_use.cli --cua-driver ~/.local/bin/cua-driver cursor-enable true
```

Make it slower and more visible:

```bash
cd ~/cua-computer-use
PYTHONPATH=src python3 -m cua_computer_use.cli --cua-driver ~/.local/bin/cua-driver cursor-motion --glide-duration-ms 1200 --dwell-after-click-ms 700 --idle-hide-ms 8000
```

Set a visible blue/purple cursor:

```bash
cd ~/cua-computer-use
PYTHONPATH=src python3 -m cua_computer_use.cli --cua-driver ~/.local/bin/cua-driver cursor-style --gradient-color '#4F8CFF' --gradient-color '#7C3AED' --bloom-color '#4F8CFF'
```

Hermes can do the same through MCP:

```bash
hermes chat -t cua-computer-use -q "用 cua-computer-use 调用 set_agent_cursor_enabled(true)，再调用 set_agent_cursor_motion，把 glide_duration_ms 设为 1200，dwell_after_click_ms 设为 700"
```

## Protocol Smoke Test

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"smoke","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  | PYTHONPATH=src python3 -m cua_computer_use.mcp_server --cua-driver ~/.local/bin/cua-driver
```

## Notes

- Element actions require `get_app_state` first for the same app/window. That mirrors `cua-driver`'s element cache model.
- `get_app_state` writes screenshots to `/tmp/cua-computer-use-<app>.png` by default to avoid sending large base64 images through text-only clients.
- Some `cua-driver` permission checks can block if macOS is waiting on TCC prompts. This facade adds per-call timeouts so agents fail clearly instead of hanging forever.
- To distribute this to other users, package this directory plus an installer step for `cua-driver`; each user must grant local macOS permissions on their own machine.
