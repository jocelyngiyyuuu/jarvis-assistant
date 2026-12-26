#!/usr/bin/env python3
"""Register Jarvis' Chrome native host for the bundled unpacked extension."""

import base64
import hashlib
import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "packaging" / "chrome-tab-bridge"
HOST_NAME = "local.jarvis.tab_bridge"


def extension_id():
    manifest = json.loads((EXTENSION / "manifest.json").read_text())
    digest = hashlib.sha256(base64.b64decode(manifest["key"])).digest()[:16]
    return "".join(chr(ord("a") + ((byte >> shift) & 15))
                   for byte in digest for shift in (4, 0))


def main():
    host = (EXTENSION / "native_host.py").resolve()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    directory = config / "google-chrome" / "NativeMessagingHosts"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{HOST_NAME}.json"
    payload = {
        "name": HOST_NAME,
        "description": "Local Jarvis Chrome tab bridge",
        "path": str(host),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{extension_id()}/"],
    }
    destination.write_text(json.dumps(payload, indent=2) + "\n")
    destination.chmod(0o600)
    print(f"Native host registered: {destination}")
    print(f"Chrome extension ID: {extension_id()}")
    print(f"Load unpacked extension from: {EXTENSION}")


if __name__ == "__main__":
    main()
