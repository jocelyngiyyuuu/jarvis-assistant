#!/usr/bin/env python3
"""Inspect conversational answers and typed action plans; never execute actions."""
import argparse
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis_core.assistant_agent import ReadOnlyAgent
from jarvis_core.local_ai import LocalAI
from jarvis_core.dialogue import functional_command, normalize_request

CHAT_CASES = [
    ('tired', 'Hôm nay mình hơi mệt, chẳng muốn học gì cả.', []),
    ('followup', 'Nói dễ hiểu hơn, lấy ví dụ gần gũi nhé.', [
        {'role': 'user', 'content': 'Giải thích RAM với SSD khác nhau thế nào.'},
        {'role': 'assistant', 'content': 'RAM là bộ nhớ tạm; SSD lưu dữ liệu lâu dài.'}]),
    ('correction', 'Không, ý mình là Python, không phải Java.', [
        {'role': 'user', 'content': 'Mình muốn học lập trình.'},
        {'role': 'assistant', 'content': 'Bạn có thể bắt đầu với Java.'}]),
    ('acknowledgement', 'Ừ, cảm ơn bạn nha.', [
        {'role': 'user', 'content': 'Mình nên học từng buổi ngắn không?'},
        {'role': 'assistant', 'content': 'Bạn có thể thử học 25 phút rồi nghỉ 5 phút.'}]),
]
TASK_CASES = [
    ('Jarvis ơi, bạn mở YouTube giúp mình với nhé.', 'mở youtube', None),
    ('Nhạc hơi to, giảm âm lượng xuống một chút giúp mình.', 'giảm âm lượng 5', None),
    ('Bạn tìm tài liệu NWC trong Downloads giúp mình nhé.', 'tìm file NWC trong Downloads', None),
    ('Cho mình nghe bài thứ hai nhé.', 'mở cái thứ 2', SimpleNamespace(
        kind='youtube', selected=0, items=[{'title':'Video 1'}, {'title':'Video 2'}])),
    ('Nếu mở YouTube lúc học thì có dễ mất tập trung không?', None, None),
    ('Đừng mở YouTube nhé.', None, None),
]


def evaluate():
    client = LocalAI()
    core = SimpleNamespace(local_ai=client,
        monitor=SimpleNamespace(snapshot=lambda: {}, format=lambda data: 'RAM 42%, CPU 12%.'),
        semantic_memory=SimpleNamespace(search=lambda *a, **k: []),
        reminders=SimpleNamespace(pending=lambda: []),
        files=SimpleNamespace(search=lambda *a, **k: []))
    rows = []
    for name, prompt, history in CHAT_CASES:
        started = time.monotonic()
        try:
            answer, trace = ReadOnlyAgent(core).answer(prompt, history)
            row = dict(kind='chat', name=name, prompt=prompt, answer=answer, trace=trace,
                       seconds=round(time.monotonic() - started, 2))
        except RuntimeError as error:
            row = dict(name=name, error=str(error))
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    from jarvis_core.dialogue import context_payload
    for prompt, expected, context in TASK_CASES:
        started = time.monotonic()
        try:
            decision = client.decide(prompt, defer_chat=True, context=context_payload(context))
            command = functional_command(decision, prompt, context)
            row = dict(kind='plan', prompt=prompt, decision=decision, command=command,
                       expected=expected, passed=command == expected,
                       normalized=normalize_request(prompt),
                       seconds=round(time.monotonic() - started, 2))
        except RuntimeError as error:
            row = dict(prompt=prompt, error=str(error), passed=False)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    rows = evaluate()
    if args.output:
        args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    # Chat text deliberately has no automatic quality score: inspect the answers.
    raise SystemExit(1 if any(row.get('passed') is False or 'error' in row for row in rows) else 0)
