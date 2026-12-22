"""Small, deterministic workflows and channel-scoped conversational references.

Only reviewed search/open operations can be chained. No model-generated shell,
message sending, deletion or power commands enter this executor.
"""

import asyncio
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass
import os
import heapq
from pathlib import Path
import re
import time

from .ai_execution import report_progress
from .text import normalize_text
from .dialogue import normalize_request, is_action_request, is_acknowledgement
from .codex_terminal import parse_codex_request, parse_codex_control


@dataclass
class Context:
    kind: str
    items: list
    updated: float
    selected: int = 0
    root: object = None
    query: str = ""
    complete: bool = False
    dialogue_focus: bool = False


class CommandExecutor:
    def __init__(self, *, ttl=300, clock=time.monotonic):
        self.ttl = ttl
        self.clock = clock
        self.contexts = OrderedDict()

    def context(self, source):
        context = self.contexts.get(source)
        if context and self.clock() - context.updated <= self.ttl:
            return context
        self.contexts.pop(source, None)
        return None

    def remember(self, source, kind, items, **kwargs):
        self.contexts[source] = Context(kind, deepcopy(items), self.clock(), **kwargs)
        self.contexts.move_to_end(source)
        while len(self.contexts) > 128:
            self.contexts.popitem(last=False)

    @staticmethod
    def ordinal(command):
        match = re.fullmatch(
            r"(?:mo|chon|phat) (?:cai|bai|video|file|ket qua) (?:thu )?"
            r"(\d+|mot|nhat|dau tien|hai|ba|bon|tu|nam|sau|bay|tam|chin|muoi)",
            normalize_text(command).rstrip(".!?"),
        )
        if not match:
            return None
        word = match[1]
        return int(word) if word.isdigit() else {
            "mot": 1, "nhat": 1, "dau tien": 1, "hai": 2, "ba": 3,
            "bon": 4, "tu": 4, "nam": 5, "sau": 6, "bay": 7,
            "tam": 8, "chin": 9, "muoi": 10,
        }[word]

    @staticmethod
    def allowed_step(command, kind=None):
        plain = normalize_text(command).rstrip(".!?")
        if re.fullmatch(r"(?:mo|vao) youtube(?: hoc| ca nhan)?", plain):
            return "youtube"
        if re.fullmatch(r"tim(?: kiem)? (?:tren )?youtube .+", plain):
            return "youtube"
        if re.fullmatch(r"tim (?:file|tai lieu) .+", plain):
            return "file"
        if kind == "youtube" and re.fullmatch(r"tim (?!file |tai lieu ).+", plain):
            return "youtube"
        if CommandExecutor.ordinal(command) is not None and kind:
            return kind
        if kind == "file" and plain in {"mo ban moi nhat", "mo file moi nhat"}:
            return kind
        return None

    async def execute(self, host, command, *, source, allow_local_ai):
        # Codex owns its entire prompt, including sequencing and negations.
        if (parse_codex_request(command) is not None
                or parse_codex_control(command) is not None):
            return await host._route_single_command(
                command, source=source, allow_local_ai=allow_local_ai
            )
        command = normalize_request(command)
        # Split only explicit sequential requests starting with search/open.
        plain = normalize_text(command)
        pieces = re.split(r"\s+(?:rồi|sau đó|tiếp theo|roi|sau do|tiep theo)\s+",
                          command.strip(), flags=re.IGNORECASE)
        workflow = len(pieces) > 1 and re.match(r"^(?:mo|vao|tim)\s", plain)
        if workflow:
            kind = None
            valid = len(pieces) <= 4
            for piece in pieces:
                kind = self.allowed_step(piece, kind)
                valid = valid and kind is not None
            if not valid:
                host.set_command_response(
                    "Quy trình hỗ trợ tối đa 4 bước tìm/mở file hoặc YouTube. "
                    "Hãy tách yêu cầu khác thành lệnh riêng."
                )
                return True
        else:
            pieces = [command]

        results = []
        for index, piece in enumerate(pieces, 1):
            if workflow:
                report_progress(f"Bước {index}/{len(pieces)}: {piece}")
            host.last_command_response = None
            handled = await self.single(host, piece, source, allow_local_ai)
            response = host.last_command_response or "Chưa xác minh được kết quả thao tác."
            results.append(f"{index}. {response}")
            if (handled is False or response.startswith(("❌", "⏳", "ℹ️"))):
                if workflow:
                    results.append("Đã dừng quy trình tại bước này.")
                break
        if workflow:
            host.set_command_response("\n\n".join(results))
        return handled

    async def single(self, host, command, source, allow_local_ai):
        context = self.context(source)
        plain = normalize_text(command).rstrip(".!?")
        number = self.ordinal(command)
        if plain in {"tiep di", "bai tiep theo", "video tiep theo", "doi sang cai khac"}:
            conversational = context and context.dialogue_focus and plain in {"tiep di", "doi sang cai khac"}
            if context and context.kind == "youtube" and context.selected and not conversational:
                number = context.selected + 1
            elif context is not None and not conversational:
                host.set_command_response("ℹ️ Hãy chọn một video trong danh sách trước.")
                return False
        if plain in {"mo cai do", "mo file do", "mo bai do"}:
            if context and len(context.items) == 1:
                number = 1
            else:
                host.set_command_response("ℹ️ Bạn muốn mở kết quả số mấy?")
                return False
        if number is not None:
            if not context or not context.items:
                host.set_command_response("ℹ️ Hãy tìm file hoặc mở/tìm YouTube trong kênh này trước.")
                return False
            if (("file" in plain.split() and context.kind != "file")
                    or (any(word in plain.split() for word in ("video", "bai"))
                        and context.kind != "youtube")):
                host.set_command_response("ℹ️ Chưa có danh sách đúng loại trong kênh này. Hãy tìm lại.")
                return False
            if not 1 <= number <= len(context.items):
                host.set_command_response("ℹ️ Số kết quả không hợp lệ.")
                return False
            if context.kind == "file":
                return await asyncio.to_thread(host.open_filesystem_path, context.items[number - 1]["path"])
            if context.items != host.youtube_videos:
                host.set_command_response("ℹ️ Danh sách YouTube đã thay đổi. Hãy tìm lại trong kênh này.")
                return False
            ok = await host.open_video(number)
            if ok:
                context.selected = number
                context.updated = self.clock()
                context.dialogue_focus = False
            return ok

        if plain in {"mo ban moi nhat", "mo file moi nhat"}:
            if not context or context.kind != "file" or not context.items:
                host.set_command_response("ℹ️ Hãy tìm file trong kênh này trước.")
                return False
            candidates = context.items
            if context.root:
                candidates = await asyncio.to_thread(
                    self.search_scoped, host, context.root, context.query
                )
            def newest():
                ranked = []
                for item in candidates:
                    path = Path(item["path"])
                    try:
                        if path.is_file():
                            ranked.append((path.stat().st_mtime_ns, str(path), path))
                    except OSError:
                        continue
                return max(ranked)[2] if ranked else None
            path = await asyncio.to_thread(newest)
            if path is None:
                host.set_command_response("❌ Các file tìm thấy không còn tồn tại.")
                return False
            return await asyncio.to_thread(host.open_filesystem_path, path)

        # Scoped file searches scan all matches rather than truncating before
        # selecting the newest file. Existing opener verifies window ownership.
        match = re.fullmatch(r"(?:tìm|tim)(?: file| tài liệu| tai lieu) (.+)", command.strip(), re.I)
        if plain in {"tim file trung", "tim file lon nhat", "tim file gan day"}:
            match = None
        if match:
            query = match[1]
            scope = re.search(r"\s+(?:trong|ở|o)\s+(Downloads|Documents|Desktop)\s*$", query, re.I)
            root = Path.home() / scope[1].capitalize() if scope else host.FILE_SEARCH_ROOT
            if scope:
                query = query[:scope.start()].strip()
            else:
                query = re.sub(r"\s+trong máy$|\s+trong may$", "", query, flags=re.I)
            if scope:
                report_progress(f"Đang tìm file trong {root.name}…")
                items = await asyncio.to_thread(self.search_scoped, host, root, query)
                host.file_search_results = items
                if not items:
                    self.remember(source, "file", [])
                    host.set_command_response(f"❌ Không tìm thấy file '{query}' trong {root}.")
                    return False
                self.remember(source, "file", items, root=root, query=query, complete=True)
                host.set_command_response(host.format_file_search_results(items[:20], f"FILE: {query}"))
                return True
            handled = await asyncio.to_thread(
                host.search_and_maybe_open_path, query, item_type="file", open_when_unique=False
            )
            self.remember(source, "file", host.file_search_results,
                          root=root, query=query)
            return handled

        if context and context.kind == "youtube" and re.fullmatch(
            r"tim (?!file |tai lieu |thu muc |tren |youtube |google ).+", plain
        ):
            command = "tìm youtube " + command.split(None, 1)[1]

        kind = self.allowed_step(command)
        if kind == "file":
            host.file_search_results = []
        handled = await host._route_single_command(command, allow_local_ai=allow_local_ai, source=source)
        response = host.last_command_response or ""
        if kind:
            items = host.youtube_videos if kind == "youtube" else host.file_search_results
            if handled and items and not response.startswith(("❌", "⏳", "ℹ️")):
                self.remember(source, kind, items)
            else:
                self.contexts.pop(source, None)
        else:
            # Ordinary chat does not discard a still-valid list. A new explicit
            # task does; selecting a result always revalidates its current owner.
            if is_action_request(command):
                self.contexts.pop(source, None)
            elif context and not is_acknowledgement(command):
                context.dialogue_focus = True
        return handled

    @staticmethod
    def search_scoped(host, root, query):
        # Scan the whole readable scope, but retain only the 20 newest matches.
        # This bounds memory while preserving an accurate newest-file choice.
        items = []
        for directory, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [name for name in dirs
                       if not host._should_skip_file_search_dir(Path(directory) / name)]
            for name in files:
                if normalize_text(query) in normalize_text(name):
                    path = Path(directory) / name
                    try:
                        if not path.is_file():
                            continue
                        entry = (path.stat().st_mtime_ns, str(path))
                    except OSError:
                        continue
                    if len(items) < 20:
                        heapq.heappush(items, entry)
                    elif entry > items[0]:
                        heapq.heapreplace(items, entry)
        return [{"path": Path(path), "type": "file"}
                for _modified, path in sorted(items, reverse=True)]
