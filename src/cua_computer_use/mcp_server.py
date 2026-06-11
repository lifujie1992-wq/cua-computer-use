"""Minimal MCP stdio server for the Codex-style computer-use facade."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from typing import Any, Callable

from . import __version__
from .driver import ComputerUseError, ComputerUseFacade, CuaDriver


def _schema(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": required or [],
        },
    }


TOOLS = [
    _schema(
        "list_apps",
        "List macOS apps known to cua-driver, including bundle IDs and running state when available.",
        {},
    ),
    _schema(
        "list_windows",
        "List top-level windows known to WindowServer.",
        {},
    ),
    _schema(
        "launch_app",
        "Launch an app in the background by display name or bundle ID.",
        {
            "name": {"type": "string", "description": "App display name, for example Calculator."},
            "bundle_id": {"type": "string", "description": "Bundle ID, for example com.apple.calculator."},
            "urls": {"type": "array", "items": {"type": "string"}, "description": "Optional URLs or paths to open."},
        },
    ),
    _schema(
        "get_app_state",
        "Get a target app window's accessibility tree and save a screenshot to a local file.",
        {
            "app": {"type": "string", "description": "App name or bundle/title substring."},
            "screenshot_out_file": {"type": "string", "description": "Optional absolute PNG output path."},
            "query": {"type": "string", "description": "Optional case-insensitive AX tree filter."},
        },
        ["app"],
    ),
    _schema(
        "perform_secondary_action",
        "Run an AX action on an element from the latest get_app_state call for that window.",
        {
            "app": {"type": "string", "description": "App name or bundle/title substring."},
            "element_index": {"type": "integer", "description": "Element index from get_app_state."},
            "action": {
                "type": "string",
                "enum": ["press", "click", "show_menu", "right_click", "pick", "confirm", "cancel", "open"],
                "description": "AX action to perform. Defaults to press.",
            },
        },
        ["app", "element_index"],
    ),
    _schema(
        "type_text",
        "Type literal text into the target app, optionally pre-focusing an indexed element.",
        {
            "app": {"type": "string", "description": "App name or bundle/title substring."},
            "text": {"type": "string", "description": "Literal text to insert."},
            "element_index": {"type": "integer", "description": "Optional element index to focus first."},
            "delay_ms": {"type": "integer", "minimum": 0, "maximum": 200, "description": "Fallback key delay."},
        },
        ["app", "text"],
    ),
    _schema(
        "set_value",
        "Set a value on an indexed accessibility element.",
        {
            "app": {"type": "string", "description": "App name or bundle/title substring."},
            "element_index": {"type": "integer", "description": "Element index from get_app_state."},
            "value": {"type": "string", "description": "Value to assign."},
        },
        ["app", "element_index", "value"],
    ),
    _schema(
        "get_agent_cursor_state",
        "Report the visual agent cursor configuration used by pointer actions.",
        {},
    ),
    _schema(
        "set_agent_cursor_enabled",
        "Show or hide the visual agent cursor overlay.",
        {
            "enabled": {"type": "boolean", "description": "True to show the overlay cursor; false to hide it."},
        },
        ["enabled"],
    ),
    _schema(
        "set_agent_cursor_style",
        "Customize the visual agent cursor colors or image.",
        {
            "gradient_colors": {
                "type": "array",
                "items": {"type": "string"},
                "description": "CSS hex color stops, for example ['#A855F7', '#6366F1']. Empty array resets.",
            },
            "bloom_color": {"type": "string", "description": "CSS hex color for glow/focus highlight. Empty string resets."},
            "image_path": {"type": "string", "description": "Absolute or ~ path to cursor image. Empty string resets."},
        },
    ),
    _schema(
        "set_agent_cursor_motion",
        "Tune the visual agent cursor flight curve and dwell timings.",
        {
            "start_handle": {"type": "number"},
            "end_handle": {"type": "number"},
            "arc_size": {"type": "number"},
            "arc_flow": {"type": "number"},
            "spring": {"type": "number"},
            "glide_duration_ms": {"type": "number", "minimum": 50, "maximum": 5000},
            "dwell_after_click_ms": {"type": "number", "minimum": 0, "maximum": 5000},
            "idle_hide_ms": {"type": "number", "minimum": 100, "maximum": 60000},
        },
    ),
]


class McpServer:
    def __init__(self, facade: ComputerUseFacade, debug: bool = False) -> None:
        self.facade = facade
        self.debug = debug
        self.handlers: dict[str, Callable[[dict[str, Any]], Any]] = {
            "list_apps": lambda args: self.facade.list_apps(),
            "list_windows": lambda args: self.facade.list_windows(),
            "launch_app": lambda args: self.facade.launch_app(
                name=args.get("name"),
                bundle_id=args.get("bundle_id"),
                urls=args.get("urls"),
            ),
            "get_app_state": lambda args: self.facade.get_app_state(
                app=args["app"],
                screenshot_out_file=args.get("screenshot_out_file"),
                query=args.get("query"),
            ),
            "perform_secondary_action": lambda args: self.facade.perform_secondary_action(
                app=args["app"],
                element_index=int(args["element_index"]),
                action=args.get("action", "press"),
            ),
            "type_text": lambda args: self.facade.type_text(
                app=args["app"],
                text=args["text"],
                element_index=args.get("element_index"),
                delay_ms=args.get("delay_ms"),
            ),
            "set_value": lambda args: self.facade.set_value(
                app=args["app"],
                element_index=int(args["element_index"]),
                value=args["value"],
            ),
            "get_agent_cursor_state": lambda args: self.facade.get_agent_cursor_state(),
            "set_agent_cursor_enabled": lambda args: self.facade.set_agent_cursor_enabled(
                enabled=bool(args["enabled"]),
            ),
            "set_agent_cursor_style": lambda args: self.facade.set_agent_cursor_style(
                gradient_colors=args.get("gradient_colors"),
                bloom_color=args.get("bloom_color"),
                image_path=args.get("image_path"),
            ),
            "set_agent_cursor_motion": lambda args: self.facade.set_agent_cursor_motion(
                start_handle=args.get("start_handle"),
                end_handle=args.get("end_handle"),
                arc_size=args.get("arc_size"),
                arc_flow=args.get("arc_flow"),
                spring=args.get("spring"),
                glide_duration_ms=args.get("glide_duration_ms"),
                dwell_after_click_ms=args.get("dwell_after_click_ms"),
                idle_hide_ms=args.get("idle_hide_ms"),
            ),
        }

    def serve(self) -> None:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
                response = self.handle(request)
            except Exception as exc:  # noqa: BLE001 - MCP server must not crash on malformed input.
                response = self._error(None, -32700, str(exc))
                if self.debug:
                    print(traceback.format_exc(), file=sys.stderr)
            if response is not None:
                print(json.dumps(response, ensure_ascii=False, separators=(",", ":")), flush=True)

    def handle(self, request: dict[str, Any]) -> dict[str, Any] | None:
        method = request.get("method")
        request_id = request.get("id")

        if method == "initialize":
            return self._result(
                request_id,
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "cua-computer-use", "version": __version__},
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "ping":
            return self._result(request_id, {})
        if method == "tools/list":
            return self._result(request_id, {"tools": TOOLS})
        if method == "tools/call":
            params = request.get("params") or {}
            name = params.get("name")
            args = params.get("arguments") or {}
            return self._result(request_id, self._call_tool(name, args))

        return self._error(request_id, -32601, f"Unsupported method: {method}")

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        handler = self.handlers.get(name)
        if handler is None:
            raise ComputerUseError(f"Unknown tool: {name}")
        try:
            structured = handler(args)
        except ComputerUseError as exc:
            return {"isError": True, "content": [{"type": "text", "text": str(exc)}]}

        text = json.dumps(structured, ensure_ascii=False, indent=2)
        return {
            "content": [{"type": "text", "text": text}],
            "structuredContent": structured,
        }

    @staticmethod
    def _result(request_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the cua-computer-use MCP stdio server.")
    parser.add_argument("--cua-driver", default=None, help="Path to cua-driver. Defaults to CUA_DRIVER_CMD or PATH.")
    parser.add_argument("--timeout", type=int, default=20, help="Per cua-driver call timeout in seconds.")
    parser.add_argument("--debug", action="store_true", help="Print Python tracebacks to stderr.")
    args = parser.parse_args(argv)

    server = McpServer(ComputerUseFacade(CuaDriver(args.cua_driver, timeout=args.timeout)), debug=args.debug)
    server.serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
