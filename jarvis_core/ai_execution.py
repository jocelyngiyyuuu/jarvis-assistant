"""AI request lifecycle, progress and cooperative cancellation.

Cancellation applies only to the read-only model phase, never desktop actions.
"""

import asyncio
from contextvars import ContextVar
from dataclasses import dataclass, field
import threading
import time

from .dialogue import (context_payload, functional_command, is_action_request,
                       is_discussion, normalize_request)


current_request = ContextVar("jarvis_request", default=None)


@dataclass
class RequestControl:
    progress: object = None
    cancelled: threading.Event = field(default_factory=threading.Event)
    task: object = None
    deadline: float = 0

    def cancel(self):
        if self.task is None or self.task.done():
            return False
        self.cancelled.set()
        self.task.cancel()
        return True


def report_progress(message, *, cancellable=False):
    control = current_request.get()
    if control and control.progress:
        control.progress(message, cancellable)


def check_cancelled():
    control = current_request.get()
    if control:
        if control.cancelled.is_set():
            raise RuntimeError("Đã dừng xử lý AI.")
        if control.deadline and time.monotonic() >= control.deadline:
            raise RuntimeError("AI đã hết thời gian xử lý; hãy thử yêu cầu ngắn hơn.")


def request_timeout(default):
    check_cancelled()
    control = current_request.get()
    if control and control.deadline:
        return max(0.1, min(default, control.deadline - time.monotonic()))
    return default


def prior_history(store, source, command):
    from .text import normalize_text

    history = store.recent_for_source(source, limit=20)
    if (history and history[-1]["role"] == "user"
            and normalize_text(normalize_request(history[-1]["content"])).rstrip("?!.,;:")
            == normalize_text(normalize_request(command)).rstrip("?!.,;:")):
        history = history[:-1]
    return history


async def run_ai(host, command, *, source, read_only):
    """Run existing routing/answer logic under one bounded AI lifecycle."""
    control = current_request.get()
    owned = control is None
    token = None
    if owned:
        control = RequestControl()
        token = current_request.set(control)
    control.deadline = time.monotonic() + 110

    async def work():
        report_progress("Đang hiểu yêu cầu…", cancellable=True)
        history = prior_history(host.CORE.conversation, source, command)
        executor = getattr(host, "COMMAND_EXECUTOR", None)
        context = executor.context(source) if executor else None
        if read_only or not is_action_request(command):
            decision = {"action": "chat", "args": {}, "reply": ""}
        else:
            decision = await asyncio.wait_for(asyncio.to_thread(
                host.CORE.local_ai.decide, command, defer_chat=True,
                history=history, context=context_payload(context),
            ), timeout=45)
        check_cancelled()
        routed = None
        if is_action_request(command) and not is_discussion(command):
            routed = functional_command(decision, command, context)
            routed = routed or host._command_from_local_ai_decision(decision, command)
        if routed:
            # The cancellable task only returns a plan. Mutations run outside it.
            return routed, None
        suggestion = host._suggest_local_ai_command(decision)
        reply = str(decision.get("reply") or "").strip()
        if suggestion or reply.lower().startswith("có phải"):
            return None, suggestion or reply
        report_progress("Đang soạn câu trả lời…", cancellable=True)
        answer, _trace = await asyncio.to_thread(host.CORE.agent.answer, command, history)
        check_cancelled()
        return None, answer

    control.task = asyncio.create_task(work())
    try:
        routed, answer = await asyncio.wait_for(control.task, timeout=110)
        control.task = None
        if routed:
            report_progress(f"Đang thực hiện: {routed}")
            return await host.route_command(routed, allow_local_ai=False, source=source)
    except asyncio.CancelledError:
        if not control.cancelled.is_set():
            raise
        answer = "Đã dừng xử lý AI."
    except asyncio.TimeoutError:
        control.cancelled.set()
        answer = "⏳ AI xử lý quá lâu. Hãy thử yêu cầu ngắn hơn."
    except RuntimeError as error:
        answer = f"❌ {error}"
    finally:
        control.task = None
        if token is not None:
            current_request.reset(token)
    import re
    match = re.search(r"Có phải bạn muốn(?: dùng lệnh)? `([^`]+)`\?", answer)
    if match:
        host._remember_command_suggestion(source, match.group(1))
    host.set_command_response(answer)
    print(f"Jarvis: {answer}")
    return True
