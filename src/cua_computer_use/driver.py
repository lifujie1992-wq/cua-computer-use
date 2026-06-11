"""Small cua-driver wrapper used by the MCP facade.

This module intentionally keeps the boundary narrow. The heavy macOS
Accessibility and screenshot work remains in cua-driver; this package exposes
stable, Codex-like tools for other agents.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_TIMEOUT_SECONDS = 20
WINDOW_LINE_RE = re.compile(
    r"^-\s+(.+?)\s+\(pid\s+(\d+)\).*?\[window_id:\s*(\d+)\]",
    re.MULTILINE,
)


class ComputerUseError(RuntimeError):
    """Raised when the local computer-use backend cannot complete a request."""


@dataclass(frozen=True)
class WindowTarget:
    app_name: str
    pid: int
    window_id: int


class CuaDriver:
    def __init__(self, command: str | None = None, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> None:
        self.command = command or os.environ.get("CUA_DRIVER_CMD") or shutil.which("cua-driver") or os.path.expanduser("~/.local/bin/cua-driver")
        self.timeout = timeout

    def ensure_available(self) -> None:
        if not self.command or not Path(self.command).exists():
            resolved = shutil.which(self.command) if self.command else None
            if not resolved:
                raise ComputerUseError(
                    "cua-driver is not installed or not on PATH. Install it first, "
                    "then set CUA_DRIVER_CMD if needed."
                )
            object.__setattr__(self, "command", resolved)

    def call(self, tool_name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        self.ensure_available()
        payload = json.dumps(args or {}, ensure_ascii=False)
        cmd = [self.command, "call", tool_name, payload, "--raw", "--compact"]
        try:
            proc = subprocess.run(
                cmd,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ComputerUseError(f"cua-driver timed out while running {tool_name}") from exc

        output = (proc.stdout or "").strip()
        if proc.returncode != 0:
            detail = (proc.stderr or output or f"exit code {proc.returncode}").strip()
            raise ComputerUseError(f"cua-driver {tool_name} failed: {detail}")

        try:
            data = json.loads(output)
        except json.JSONDecodeError as exc:
            detail = ((proc.stderr or "") + "\n" + output).strip()
            raise ComputerUseError(f"cua-driver {tool_name} returned non-JSON output: {detail[:1000]}") from exc

        if data.get("isError"):
            text = self.text_from_result(data)
            raise ComputerUseError(text or f"cua-driver {tool_name} returned isError=true")
        return data

    @staticmethod
    def structured(result: dict[str, Any]) -> dict[str, Any]:
        value = result.get("structuredContent")
        return value if isinstance(value, dict) else {}

    @staticmethod
    def text_from_result(result: dict[str, Any]) -> str:
        pieces: list[str] = []
        for block in result.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "text":
                pieces.append(str(block.get("text") or ""))
        return "\n".join(piece for piece in pieces if piece)


class ComputerUseFacade:
    def __init__(self, driver: CuaDriver | None = None) -> None:
        self.driver = driver or CuaDriver()

    def list_apps(self) -> dict[str, Any]:
        result = self.driver.call("list_apps")
        return {
            "summary": self.driver.text_from_result(result),
            "apps": self.driver.structured(result).get("apps", []),
            "raw": result,
        }

    def list_windows(self) -> dict[str, Any]:
        result = self.driver.call("list_windows")
        structured = self.driver.structured(result)
        return {
            "summary": self.driver.text_from_result(result),
            "windows": structured.get("windows", []),
            "current_space_id": structured.get("current_space_id"),
            "raw": result,
        }

    def get_app_state(self, app: str, screenshot_out_file: str | None = None, query: str | None = None) -> dict[str, Any]:
        target = self._resolve_window(app)
        screenshot_path = screenshot_out_file or self._default_screenshot_path(app)
        args: dict[str, Any] = {
            "pid": target.pid,
            "window_id": target.window_id,
            "screenshot_out_file": screenshot_path,
        }
        if query:
            args["query"] = query

        result = self.driver.call("get_window_state", args)
        structured = self.driver.structured(result)
        return {
            "app": target.app_name,
            "pid": target.pid,
            "window_id": target.window_id,
            "summary": self.driver.text_from_result(result),
            "state": structured,
            "screenshot_file": structured.get("screenshot_file_path") or screenshot_path,
            "raw": result,
        }

    def perform_secondary_action(self, app: str, element_index: int, action: str = "press") -> dict[str, Any]:
        target = self._resolve_window(app)
        result = self.driver.call(
            "click",
            {
                "pid": target.pid,
                "window_id": target.window_id,
                "element_index": element_index,
                "action": self._normalize_action(action),
            },
        )
        return {"summary": self.driver.text_from_result(result), "raw": result}

    def type_text(self, app: str, text: str, element_index: int | None = None, delay_ms: int | None = None) -> dict[str, Any]:
        target = self._resolve_window(app)
        args: dict[str, Any] = {"pid": target.pid, "text": text}
        if element_index is not None:
            args["window_id"] = target.window_id
            args["element_index"] = element_index
        if delay_ms is not None:
            args["delay_ms"] = delay_ms
        result = self.driver.call("type_text", args)
        return {"summary": self.driver.text_from_result(result), "raw": result}

    def set_value(self, app: str, element_index: int, value: str) -> dict[str, Any]:
        target = self._resolve_window(app)
        result = self.driver.call(
            "set_value",
            {
                "pid": target.pid,
                "window_id": target.window_id,
                "element_index": element_index,
                "value": value,
            },
        )
        return {"summary": self.driver.text_from_result(result), "raw": result}

    def launch_app(self, name: str | None = None, bundle_id: str | None = None, urls: list[str] | None = None) -> dict[str, Any]:
        args: dict[str, Any] = {}
        if bundle_id:
            args["bundle_id"] = bundle_id
        elif name:
            args["name"] = name
        else:
            raise ComputerUseError("launch_app requires name or bundle_id")
        if urls:
            args["urls"] = urls
        result = self.driver.call("launch_app", args)
        return {"summary": self.driver.text_from_result(result), "app": self.driver.structured(result), "raw": result}

    def get_agent_cursor_state(self) -> dict[str, Any]:
        result = self.driver.call("get_agent_cursor_state")
        return {
            "summary": self.driver.text_from_result(result),
            "state": self.driver.structured(result),
            "raw": result,
        }

    def set_agent_cursor_enabled(self, enabled: bool) -> dict[str, Any]:
        result = self.driver.call("set_agent_cursor_enabled", {"enabled": enabled})
        return {
            "summary": self.driver.text_from_result(result),
            "raw": result,
        }

    def set_agent_cursor_style(
        self,
        gradient_colors: list[str] | None = None,
        bloom_color: str | None = None,
        image_path: str | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {}
        if gradient_colors is not None:
            args["gradient_colors"] = gradient_colors
        if bloom_color is not None:
            args["bloom_color"] = bloom_color
        if image_path is not None:
            args["image_path"] = image_path
        result = self.driver.call("set_agent_cursor_style", args)
        return {
            "summary": self.driver.text_from_result(result),
            "raw": result,
        }

    def set_agent_cursor_motion(
        self,
        start_handle: float | None = None,
        end_handle: float | None = None,
        arc_size: float | None = None,
        arc_flow: float | None = None,
        spring: float | None = None,
        glide_duration_ms: float | None = None,
        dwell_after_click_ms: float | None = None,
        idle_hide_ms: float | None = None,
    ) -> dict[str, Any]:
        values = {
            "start_handle": start_handle,
            "end_handle": end_handle,
            "arc_size": arc_size,
            "arc_flow": arc_flow,
            "spring": spring,
            "glide_duration_ms": glide_duration_ms,
            "dwell_after_click_ms": dwell_after_click_ms,
            "idle_hide_ms": idle_hide_ms,
        }
        args = {key: value for key, value in values.items() if value is not None}
        result = self.driver.call("set_agent_cursor_motion", args)
        return {
            "summary": self.driver.text_from_result(result),
            "raw": result,
        }

    def _resolve_window(self, app: str) -> WindowTarget:
        windows_result = self.driver.call("list_windows")
        windows = self.driver.structured(windows_result).get("windows") or []
        matches = [w for w in windows if self._window_matches(w, app)]
        if not matches:
            matches = self._parse_text_windows(self.driver.text_from_result(windows_result), app)
        if not matches:
            raise ComputerUseError(
                f"No visible/current-space window found for {app!r}. "
                "Launch the app first or pass an app with an on-screen window."
            )
        selected = matches[0]
        return WindowTarget(
            app_name=str(selected.get("app_name") or selected.get("app") or app),
            pid=int(selected["pid"]),
            window_id=int(selected["window_id"]),
        )

    @staticmethod
    def _window_matches(window: dict[str, Any], app: str) -> bool:
        needle = app.lower()
        candidates = [
            window.get("app_name"),
            window.get("app"),
            window.get("bundle_id"),
            window.get("owner_name"),
            window.get("title"),
        ]
        return any(needle in str(candidate or "").lower() for candidate in candidates)

    @staticmethod
    def _parse_text_windows(text: str, app: str) -> list[dict[str, Any]]:
        needle = app.lower()
        parsed = []
        for match in WINDOW_LINE_RE.finditer(text):
            name = match.group(1).strip()
            if needle in name.lower():
                parsed.append({"app_name": name, "pid": int(match.group(2)), "window_id": int(match.group(3))})
        return parsed

    @staticmethod
    def _normalize_action(action: str) -> str:
        normalized = action.strip().lower().replace(" ", "_")
        aliases = {
            "press": "press",
            "click": "press",
            "show_menu": "show_menu",
            "right_click": "show_menu",
            "pick": "pick",
            "confirm": "confirm",
            "cancel": "cancel",
            "open": "open",
        }
        if normalized not in aliases:
            raise ComputerUseError(f"Unsupported secondary action: {action}")
        return aliases[normalized]

    @staticmethod
    def _default_screenshot_path(app: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", app).strip("_") or "app"
        return str(Path(tempfile.gettempdir()) / f"cua-computer-use-{safe}.png")
