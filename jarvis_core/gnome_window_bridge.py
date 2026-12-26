#!/usr/bin/python3
"""Small system-Python D-Bus client for Jarvis' GNOME Shell extension."""

import json
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402


BUS_NAME = "local.jarvis.WindowBridge"
OBJECT_PATH = "/local/jarvis/WindowBridge"


def main():
    if len(sys.argv) not in {2, 3} or sys.argv[1] not in {"list", "close"}:
        return 2
    try:
        proxy = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None,
            BUS_NAME, OBJECT_PATH, BUS_NAME, None,
        )
        method = "ListWindows" if sys.argv[1] == "list" else "CloseWindow"
        args = None if method == "ListWindows" else GLib.Variant("(s)", (sys.argv[2],))
        result = proxy.call_sync(method, args, Gio.DBusCallFlags.NONE, 3000, None)
        print(result.unpack()[0])
        return 0
    except (GLib.Error, ValueError) as error:
        print(json.dumps({"ok": False, "error": str(error)[:150]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
