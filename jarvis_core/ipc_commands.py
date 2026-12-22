"""Versioned optional progress frames for the local command socket."""

import json

from .ai_execution import RequestControl, current_request


class CommandServer:
    def __init__(self):
        self.requests = {}

    async def handle(self, host, reader, writer):
        def write(payload):
            writer.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))

        try:
            while line := await reader.readline():
                key = None
                registered = False
                try:
                    request = json.loads(line.decode("utf-8"))
                    source = str(request.get("source", "gtk")).strip() or "gtk"
                    request_id = str(request.get("request_id", ""))[:128]
                    key = (source, request_id) if request_id else None
                    if request.get("cancel"):
                        control = self.requests.get(key)
                        stopped = bool(control and control.cancel())
                        write({"ok": True, "response": "Đang dừng AI…" if stopped
                               else "Hiện không có bước AI có thể dừng."})
                        await writer.drain()
                        continue
                    if "notify" in request:
                        notice = request["notify"]
                        if not isinstance(notice, str) or not notice.strip() or len(notice) > 1000:
                            raise ValueError("Thông báo cần từ 1 đến 1000 ký tự.")
                        async with host.discord_command_lock:
                            host.set_command_response(notice.strip())
                            host.CORE.conversation.add("notification", "assistant", notice.strip())
                            host.speak_last_response()
                        write({"ok": True, "response": notice.strip()})
                        await writer.drain()
                        continue
                    command = str(request.get("command", "")).strip()
                    if not command:
                        raise ValueError("Lệnh không được để trống.")
                    if key in self.requests:
                        raise ValueError("Mã yêu cầu đang được sử dụng.")

                    def progress(message, cancellable):
                        if request.get("progress"):
                            write({"type": "progress", "message": message,
                                   "cancellable": cancellable})

                    control = RequestControl(progress=progress)
                    if key:
                        self.requests[key] = control
                        registered = True
                    silent = bool(request.get("silent", False))
                    original_command = command
                    if not silent:
                        host.CORE.conversation.add(source, "user", command)
                    command, note = host.resolve_command_confirmation(command, source)
                    progress("Đang chờ xử lý…", False)
                    async with host.discord_command_lock:
                        token = current_request.set(control)
                        try:
                            host.last_command_response = None
                            host.last_response_attachment = None
                            progress("Đang xử lý yêu cầu…", False)
                            if note and command == original_command:
                                host.set_command_response(note)
                            else:
                                await host.route_command(command, source=source)
                            response = host.last_command_response or "Chưa xác minh được kết quả thao tác."
                            attachment = host.last_response_attachment
                            if not silent:
                                host.speak_last_response()
                        finally:
                            current_request.reset(token)
                    if not silent and host.classify_remote_command(command) != "sensitive":
                        host.CORE.conversation.add(source, "assistant", response)
                    payload = {"ok": True, "response": response, "attachment": attachment}
                except Exception as error:
                    payload = {"ok": False, "response": f"Không thể xử lý lệnh: {error}"}
                finally:
                    if registered:
                        self.requests.pop(key, None)
                write(payload)
                await writer.drain()
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass
