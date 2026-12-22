"""Blocking client for both legacy final replies and optional progress frames."""

import json
import socket


def send_request(socket_path, request, *, on_progress=None, timeout=120):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(str(socket_path))
        client.sendall((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))
        with client.makefile("rb") as stream:
            for line in stream:
                payload = json.loads(line.decode("utf-8"))
                if payload.get("type") == "progress":
                    if on_progress:
                        on_progress(payload)
                    continue
                if not payload.get("ok"):
                    raise RuntimeError(payload.get("response", "Lệnh thất bại."))
                return payload["response"]
    raise RuntimeError("Jarvis nền đã đóng kết nối.")
