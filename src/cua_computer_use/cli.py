"""Human-friendly CLI for quick local checks."""

from __future__ import annotations

import argparse
import json

from .driver import ComputerUseFacade, CuaDriver
from .mcp_server import main as mcp_main


def main() -> int:
    parser = argparse.ArgumentParser(prog="cua-computer-use")
    parser.add_argument("--cua-driver", default=None, help="Path to cua-driver.")
    parser.add_argument("--timeout", type=int, default=20, help="Per call timeout in seconds.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("mcp", help="Run MCP stdio server.")
    sub.add_parser("list-apps", help="List known apps.")
    sub.add_parser("list-windows", help="List windows.")

    state = sub.add_parser("state", help="Get app state.")
    state.add_argument("app")
    state.add_argument("--screenshot-out-file")
    state.add_argument("--query")

    launch = sub.add_parser("launch", help="Launch app by name or bundle ID.")
    launch.add_argument("--name")
    launch.add_argument("--bundle-id")
    launch.add_argument("--url", action="append", dest="urls")

    sub.add_parser("cursor-state", help="Show visual agent cursor state.")

    cursor_enable = sub.add_parser("cursor-enable", help="Enable or disable the visual agent cursor.")
    cursor_enable.add_argument("enabled", choices=["true", "false"])

    cursor_style = sub.add_parser("cursor-style", help="Set visual agent cursor style.")
    cursor_style.add_argument("--gradient-color", action="append", dest="gradient_colors")
    cursor_style.add_argument("--bloom-color")
    cursor_style.add_argument("--image-path")

    cursor_motion = sub.add_parser("cursor-motion", help="Set visual agent cursor motion.")
    cursor_motion.add_argument("--glide-duration-ms", type=float)
    cursor_motion.add_argument("--dwell-after-click-ms", type=float)
    cursor_motion.add_argument("--idle-hide-ms", type=float)
    cursor_motion.add_argument("--arc-size", type=float)
    cursor_motion.add_argument("--arc-flow", type=float)
    cursor_motion.add_argument("--spring", type=float)

    args = parser.parse_args()
    if args.command == "mcp":
        mcp_args = ["--timeout", str(args.timeout)]
        if args.cua_driver:
            mcp_args.extend(["--cua-driver", args.cua_driver])
        return mcp_main(mcp_args)

    facade = ComputerUseFacade(CuaDriver(args.cua_driver, timeout=args.timeout))
    if args.command == "list-apps":
        result = facade.list_apps()
    elif args.command == "list-windows":
        result = facade.list_windows()
    elif args.command == "state":
        result = facade.get_app_state(args.app, args.screenshot_out_file, args.query)
    elif args.command == "launch":
        result = facade.launch_app(name=args.name, bundle_id=args.bundle_id, urls=args.urls)
    elif args.command == "cursor-state":
        result = facade.get_agent_cursor_state()
    elif args.command == "cursor-enable":
        result = facade.set_agent_cursor_enabled(args.enabled == "true")
    elif args.command == "cursor-style":
        result = facade.set_agent_cursor_style(
            gradient_colors=args.gradient_colors,
            bloom_color=args.bloom_color,
            image_path=args.image_path,
        )
    elif args.command == "cursor-motion":
        result = facade.set_agent_cursor_motion(
            glide_duration_ms=args.glide_duration_ms,
            dwell_after_click_ms=args.dwell_after_click_ms,
            idle_hide_ms=args.idle_hide_ms,
            arc_size=args.arc_size,
            arc_flow=args.arc_flow,
            spring=args.spring,
        )
    else:
        parser.error(f"unknown command {args.command}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
