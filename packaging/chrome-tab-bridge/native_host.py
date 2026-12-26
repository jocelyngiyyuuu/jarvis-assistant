#!/usr/bin/python3
"""Native messaging relay between one Chrome profile and local Jarvis."""

import json
import os
import select
import socket
import struct
import sys
import time
import uuid
from pathlib import Path


MAX_MESSAGE = 1024 * 1024


def read_exact(fd, size, deadline):
    output = bytearray()
    while len(output) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            return None
        chunk = os.read(fd, size - len(output))
        if not chunk:
            return None
        output.extend(chunk)
    return bytes(output)


def receive_native(timeout):
    deadline = time.monotonic() + timeout
    header = read_exact(0, 4, deadline)
    if header is None:
        return None
    length = struct.unpack("=I", header)[0]
    if length > MAX_MESSAGE:
        return None
    body = read_exact(0, length, deadline)
    if body is None:
        return None
    try:
        return json.loads(body)
    except (UnicodeDecodeError, ValueError):
        return None


def send_native(message):
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_MESSAGE:
        raise ValueError("native message too large")
    frame = struct.pack("=I", len(body)) + body
    while frame:
        written = os.write(1, frame)
        if written <= 0:
            raise BrokenPipeError("Chrome native messaging port closed")
        frame = frame[written:]


def bridge_root():
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    root = runtime / f"jarvis-tab-bridge-{os.getuid()}"
    root.mkdir(mode=0o700, exist_ok=True)
    root.chmod(0o700)
    return root


def handle_connection(connection):
    connection.settimeout(2)
    with connection.makefile("rb") as reader:
        line = reader.readline(MAX_MESSAGE + 1)
    if not line or len(line) > MAX_MESSAGE:
        return
    try:
        request = json.loads(line)
    except (UnicodeDecodeError, ValueError):
        return
    if not isinstance(request, dict) or request.get("action") not in {"list", "close"}:
        return
    request_id = uuid.uuid4().hex
    send_native({**request, "request_id": request_id})
    answer = receive_native(8)
    if not isinstance(answer, dict) or answer.get("request_id") != request_id:
        answer = {"ok": False, "error": "extension_timeout"}
    connection.sendall(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")


def main():
    root = bridge_root()
    path = root / f"bridge-{os.getpid()}-{uuid.uuid4().hex}.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        path.chmod(0o600)
        server.listen(2)
        server.settimeout(1)
        try:
            while True:
                if select.select([0], [], [], 0)[0]:
                    # Chrome closed the native messaging port.
                    marker = os.read(0, 1)
                    if not marker:
                        break
                    break
                try:
                    connection, _ = server.accept()
                except socket.timeout:
                    continue
                with connection:
                    try:
                        handle_connection(connection)
                    except (BrokenPipeError, OSError, ValueError):
                        pass
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
