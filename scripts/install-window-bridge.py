#!/usr/bin/env python3
"""Install the reviewed GNOME Shell bridge into this user's extension folder."""

import subprocess
import tempfile
import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "packaging" / "gnome-window-bridge"
UUID = "jarvis-window-bridge@local"
def main():
    with tempfile.TemporaryDirectory(prefix="jarvis-window-bridge-") as temporary:
        subprocess.run(
            ["gnome-extensions", "pack", "--force", "--out-dir", temporary, str(SOURCE)],
            check=True,
        )
        bundle = Path(temporary) / f"{UUID}.shell-extension.zip"
        subprocess.run(["gnome-extensions", "install", "--force", str(bundle)], check=True)
    installed = subprocess.run(
        ["gnome-extensions", "info", UUID], capture_output=True, check=False,
    ).returncode == 0
    if installed:
        subprocess.run(["gnome-extensions", "enable", UUID], check=True)
        print(f"GNOME window bridge installed and enabled: {UUID}")
        return
    current = subprocess.run(
        ["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    enabled = ast.literal_eval(current.removeprefix("@as "))
    if UUID not in enabled:
        enabled.append(UUID)
        subprocess.run(
            ["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(enabled)],
            check=True,
        )
    print(f"GNOME window bridge installed: {UUID}. Đăng xuất và đăng nhập lại để GNOME tải tiện ích.")


if __name__ == "__main__":
    main()
