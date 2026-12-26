"""Query local Chrome extension bridges for tabs across installed profiles."""

import json
import os
import socket
import stat
import time
from pathlib import Path


class TabInventory:
    def __init__(self, runtime_dir=None):
        runtime = Path(runtime_dir or os.environ.get("XDG_RUNTIME_DIR")
                       or f"/run/user/{os.getuid()}")
        self.root = runtime / f"jarvis-tab-bridge-{os.getuid()}"

    def _bridges(self):
        try:
            if self.root.stat().st_mode & 0o077:
                return []
            paths = sorted(self.root.glob("bridge-*.sock"))
        except OSError:
            return []
        sockets = []
        for path in paths:
            try:
                if stat.S_ISSOCK(path.stat().st_mode):
                    sockets.append(path)
            except OSError:
                continue
        return sockets

    @staticmethod
    def _request(path, payload):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(10)
                client.connect(str(path))
                client.sendall(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
                with client.makefile("rb") as reader:
                    response = reader.readline(1024 * 1024 + 1)
            if not response or len(response) > 1024 * 1024:
                return None
            result = json.loads(response)
        except (OSError, UnicodeDecodeError, ValueError):
            return None
        return result if isinstance(result, dict) else None

    def snapshot(self):
        bridges = self._bridges()
        rows = []
        working = 0
        for bridge in bridges:
            result = self._request(bridge, {"action": "list"})
            if not result or not result.get("ok") or not isinstance(result.get("tabs"), list):
                continue
            working += 1
            for tab in result["tabs"]:
                if (not isinstance(tab, dict)
                        or not isinstance(tab.get("id"), int)
                        or not isinstance(tab.get("window_id"), int)
                        or not isinstance(tab.get("title"), str)
                        or not isinstance(tab.get("url"), str)):
                    continue
                rows.append({"bridge": str(bridge), "id": tab["id"],
                             "window_id": tab["window_id"],
                             "title": tab["title"], "url": tab["url"]})
        return {"tabs": rows, "detected": len(bridges), "connected": working}

    def list_tabs(self):
        snapshot = self.snapshot()
        return snapshot["tabs"] if snapshot["connected"] else None

    def close_tab(self, tab):
        bridge = Path(tab.get("bridge", ""))
        if bridge.parent != self.root or bridge not in self._bridges():
            return False
        current = self._request(bridge, {"action": "list"})
        if not current or not current.get("ok") or not isinstance(current.get("tabs"), list):
            return False
        matches = [row for row in current["tabs"] if isinstance(row, dict) and (
            row.get("id") == tab.get("id")
            and row.get("window_id") == tab.get("window_id")
            and row.get("url") == tab.get("url")
            and isinstance(row.get("title"), str)
        )]
        if len(matches) != 1:
            return False
        identity = {key: matches[0][key] for key in ("id", "window_id", "title", "url")}
        result = self._request(bridge, {"action": "close", "tab": identity})
        if not result or not result.get("ok"):
            return False
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            after = self._request(bridge, {"action": "list"})
            if after and after.get("ok") and isinstance(after.get("tabs"), list):
                if all(row.get("id") != tab["id"] for row in after["tabs"]):
                    return True
            elif bridge not in self._bridges():
                # Chrome may stop the native host when its last tab closes.
                return True
            time.sleep(0.1)
        return False
