import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from jarvis_core.ai_execution import RequestControl, current_request, run_ai
from jarvis_core.assistant_agent import ReadOnlyAgent
from jarvis_core.ipc_commands import CommandServer
from jarvis_core.ipc_client import send_request


class AILifecycleTests(unittest.IsolatedAsyncioTestCase):
    def host(self):
        core = Mock()
        core.conversation.recent_for_source.return_value = []
        core.local_ai.decide.return_value = {'action': 'chat', 'args': {}, 'reply': ''}
        core.agent.answer.return_value = ('Answer', [])
        return SimpleNamespace(CORE=core, _command_from_local_ai_decision=Mock(return_value=None),
            _suggest_local_ai_command=Mock(return_value=None),
            _remember_command_suggestion=Mock(), set_command_response=Mock(),
            route_command=AsyncMock(return_value=True))

    async def test_read_only_question_skips_router_and_preserves_progress(self):
        host = self.host()
        progress = Mock()
        token = current_request.set(RequestControl(progress=progress))
        try:
            await run_ai(host, 'Question', source='gtk', read_only=True)
        finally:
            current_request.reset(token)
        host.CORE.local_ai.decide.assert_not_called()
        host.CORE.agent.answer.assert_called_once_with('Question', [])
        host.set_command_response.assert_called_once_with('Answer')
        self.assertTrue(any(call.args[1] for call in progress.call_args_list))

    async def test_mutation_runs_after_cancellable_phase_has_finished(self):
        host = self.host()
        host._command_from_local_ai_decision.return_value = 'mở gmail học'
        control = RequestControl()
        async def route(*args, **kwargs):
            self.assertIsNone(control.task)
            self.assertFalse(control.cancel())
            return True
        host.route_command.side_effect = route
        token = current_request.set(control)
        try:
            await run_ai(host, 'mở gmail học', source='gtk', read_only=False)
        finally:
            current_request.reset(token)
        host.CORE.agent.answer.assert_not_called()

    async def test_cancelled_request_never_routes_an_action(self):
        host = self.host()
        control = RequestControl()
        token = current_request.set(control)
        entered = asyncio.Event()
        async def worker(function, *args, **kwargs):
            entered.set()
            await asyncio.Event().wait()
        from unittest.mock import patch
        try:
            with patch('jarvis_core.ai_execution.asyncio.to_thread', new=worker):
                task = asyncio.create_task(run_ai(host, 'Question', source='gtk', read_only=False))
                await entered.wait()
                self.assertTrue(control.cancel())
                await task
        finally:
            current_request.reset(token)
        host.route_command.assert_not_awaited()
        host.set_command_response.assert_called_once_with('Đã dừng xử lý AI.')


class EvidencePrefetchTests(unittest.TestCase):
    def test_status_needs_one_inference_with_real_evidence(self):
        core = Mock()
        core.monitor.snapshot.return_value = {'ram': 42}
        core.monitor.format.return_value = 'RAM 42%'
        core.local_ai.tool_chat.return_value = {'content': 'RAM hiện dùng 42%.'}
        answer, trace = ReadOnlyAgent(core).answer('Máy đang dùng bao nhiêu RAM?')
        self.assertEqual(trace, ['get_system_status'])
        self.assertIn('42%', answer)
        core.local_ai.tool_chat.assert_called_once()
        messages, tools = core.local_ai.tool_chat.call_args.args
        self.assertEqual(tools, [])
        self.assertIn('RAM 42%', messages[-1]['content'])

    def test_punctuation_does_not_bypass_status_evidence(self):
        for prompt in ('Máy đang dùng bao nhiêu RAM?', 'Kiểm tra CPU!', 'Uptime hiện bao nhiêu?'):
            with self.subTest(prompt=prompt):
                self.assertEqual(ReadOnlyAgent.required_tool(prompt), 'get_system_status')

    def test_reminders_are_fetched_before_inference(self):
        core = Mock()
        core.reminders.pending.return_value = []
        core.local_ai.tool_chat.return_value = {'content': 'Không có lời nhắc.'}
        answer, trace = ReadOnlyAgent(core).answer('Tôi có lời nhắc nào ngày mai?')
        self.assertEqual(trace, ['list_pending_reminders'])
        core.reminders.pending.assert_called_once()
        core.local_ai.tool_chat.assert_called_once()


class IPCProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'ipc.sock'
        self.handler = CommandServer()
        self.host = SimpleNamespace(
            CORE=SimpleNamespace(conversation=Mock()),
            discord_command_lock=asyncio.Lock(),
            last_command_response=None, last_response_attachment=None,
            resolve_command_confirmation=lambda command, source: (command, None),
            classify_remote_command=lambda command: 'normal',
            speak_last_response=Mock(),
        )
        async def route(command, **kwargs):
            from jarvis_core.ai_execution import report_progress
            report_progress('Reading data', cancellable=False)
            self.host.last_command_response = 'Final answer'
            return True
        self.host.route_command = route
        self.server = await asyncio.start_unix_server(
            lambda reader, writer: self.handler.handle(self.host, reader, writer), path=self.path
        )

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()
        self.temp.cleanup()

    async def test_old_client_receives_only_final_response(self):
        reader, writer = await asyncio.open_unix_connection(self.path)
        writer.write(b'{"command":"hello"}\n')
        await writer.drain()
        payload = json.loads(await reader.readline())
        self.assertEqual(payload['response'], 'Final answer')
        self.assertNotIn('type', payload)
        writer.close()
        await writer.wait_closed()

    async def test_local_completion_notification_uses_jarvis_voice_and_timeline(self):
        self.host.CORE.base_dir = Path(self.temp.name)
        self.host.set_command_response = Mock()
        self.host.route_command = AsyncMock()
        reader, writer = await asyncio.open_unix_connection(self.path)
        writer.write((json.dumps({'notify': 'Đã hoàn tất cập nhật Jarvis.'}) + '\n').encode())
        await writer.drain()
        payload = json.loads(await reader.readline())
        self.assertTrue(payload['ok'])
        self.host.route_command.assert_not_called()
        self.host.speak_last_response.assert_called_once()
        self.host.CORE.conversation.add.assert_called_once_with(
            'notification', 'assistant', 'Đã hoàn tất cập nhật Jarvis.')
        writer.close()
        await writer.wait_closed()

    async def test_client_parses_multiple_progress_frames_before_final(self):
        progress = Mock()
        result = await asyncio.to_thread(send_request, self.path, {
            'command': 'hello', 'request_id': '1', 'progress': True,
        }, on_progress=progress)
        self.assertEqual(result, 'Final answer')
        self.assertEqual(progress.call_count, 3)
        self.assertEqual(self.handler.requests, {})

    async def test_cancel_uses_separate_connection_without_waiting_for_command_lock(self):
        entered = asyncio.Event()
        async def route(command, **kwargs):
            control = current_request.get()
            control.task = asyncio.create_task(asyncio.Event().wait())
            entered.set()
            try:
                await control.task
            except asyncio.CancelledError:
                self.host.last_command_response = 'Cancelled'
            return True
        self.host.route_command = route
        task = asyncio.create_task(asyncio.to_thread(send_request, self.path, {
            'command': 'hello', 'request_id': '1', 'source': 'gtk',
        }))
        await entered.wait()
        foreign = await asyncio.to_thread(send_request, self.path, {
            'cancel': True, 'request_id': '1', 'source': 'discord',
        })
        self.assertIn('không có', foreign)
        result = await asyncio.to_thread(send_request, self.path, {
            'cancel': True, 'request_id': '1', 'source': 'gtk',
        })
        self.assertIn('dừng', result)
        self.assertEqual(await task, 'Cancelled')
        self.assertEqual(self.handler.requests, {})
