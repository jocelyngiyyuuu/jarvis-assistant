"""Enumerate and close exact GNOME windows, including native Wayland apps."""

import json
import re
import subprocess
import time
from pathlib import Path

from .window_manager import FileWindowManager


PROTECTED_CLASSES = {
    "terminal", "gnome-terminal", "gnome-terminal-server", "xterm",
    "konsole", "kitty", "alacritty", "tilix", "xfce4-terminal",
    "terminator", "foot", "wezterm", "ghostty", "guake", "ptyxis",
    "kgx", "gnome-console", "jarvis",
}


def is_protected_window(window):
    components = {
        part for part in re.split(
            r"[.\s]+", f"{window.get('wm_class', '')} {window.get('app_id', '')}".casefold()
        ) if part
    }
    return bool(components & PROTECTED_CLASSES) or (
        str(window.get("app_id", "")).casefold() == "com.jarvis.assistant"
    )


class WindowInventory:
    def __init__(self):
        self.helper = Path(__file__).with_name("gnome_window_bridge.py")
        self.last_close_error = None

    def _request(self, action, identity=None):
        command = ["/usr/bin/python3", str(self.helper), action]
        if identity is not None:
            command.append(json.dumps(identity, ensure_ascii=False))
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, check=False, timeout=5,
            )
            payload = json.loads(result.stdout)
        except (FileNotFoundError, subprocess.SubprocessError, ValueError):
            return None
        return payload if result.returncode == 0 else None

    def list_windows(self):
        rows = self._request("list")
        if not isinstance(rows, list):
            return None
        return [row for row in rows if isinstance(row, dict)
                and isinstance(row.get("sequence"), int)
                and isinstance(row.get("pid"), int)
                and isinstance(row.get("title"), str)
                and isinstance(row.get("wm_class"), str)
                and isinstance(row.get("app_id"), str)]

    def close_window(self, identity, *, require_title=False):
        self.last_close_error = None
        if is_protected_window(identity):
            self.last_close_error = "protected"
            return False
        chrome = bool(re.search(r"chrome|chromium", (
            identity.get("wm_class", "") + " " + identity.get("app_id", "")), re.I))
        process = None
        if chrome:
            pid = identity.get("pid")
            start = FileWindowManager._process_start_time(pid)
            profile = FileWindowManager._chrome_process_profile(pid)
            if start is None or profile is None:
                self.last_close_error = "browser_unverified"
                return False
            process = (start, profile)
        current = self.list_windows()
        if current is None:
            self.last_close_error = "bridge_unavailable"
            return False
        matches = [row for row in current if all(
            row.get(key) == identity.get(key)
            for key in ("sequence", "pid", "wm_class", "app_id")
        )]
        if len(matches) != 1 or is_protected_window(matches[0]):
            self.last_close_error = "window_changed"
            return False
        current_identity = matches[0]
        # Code adds the Welcome page name after its first window is mapped.
        welcome = (
            identity["wm_class"].casefold() in {"code", "code_code"}
            and identity["title"] == "Jarvis - Visual Studio Code"
            and current_identity["title"] == "Welcome - Jarvis - Visual Studio Code"
        )
        if require_title and current_identity["title"] != identity["title"] and not welcome:
            self.last_close_error = "window_changed"
            return False
        if process is not None and process != (
            FileWindowManager._process_start_time(current_identity["pid"]),
            FileWindowManager._chrome_process_profile(current_identity["pid"]),
        ):
            self.last_close_error = "browser_unverified"
            return False
        result = self._request("close", current_identity)
        if not isinstance(result, dict) or not result.get("ok"):
            error = result.get("error") if isinstance(result, dict) else None
            self.last_close_error = {
                "window_cannot_close": "app_refused",
                "window_changed_or_protected": "window_changed",
            }.get(error, "bridge_unavailable")
            return False
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            after = self.list_windows()
            if after is None:
                self.last_close_error = "bridge_unavailable"
                return False
            if all(row.get("sequence") != identity.get("sequence") for row in after):
                return True
            time.sleep(0.1)
        self.last_close_error = "still_open"
        return False

    def close_all(self):
        windows = self.list_windows()
        if windows is None:
            return None
        targets = [row for row in windows if not is_protected_window(row)]
        closed = sum(self.close_window(row) for row in targets)
        return closed == len(targets), closed, len(targets) - closed
