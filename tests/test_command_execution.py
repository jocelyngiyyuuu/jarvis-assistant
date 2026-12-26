import asyncio
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from jarvis_core.command_execution import CommandExecutor
from jarvis_core.action_verification import verify_youtube_navigation, youtube_video_id


class CommandExecutionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.executor = CommandExecutor()
        self.host = SimpleNamespace(
            youtube_videos=[], file_search_results=[], last_command_response=None,
            open_video=AsyncMock(return_value=True),
            open_filesystem_path=Mock(return_value=True),
            FILE_SEARCH_ROOT=Path.home(),
            _should_skip_file_search_dir=lambda path: False,
            format_file_search_results=lambda items, title: title,
        )
        self.host.set_command_response = lambda text: setattr(self.host, 'last_command_response', text)
        async def route(command, **kwargs):
            if 'youtube' in command.lower():
                self.host.youtube_videos = [
                    {'title': 'One', 'url': 'https://www.youtube.com/watch?v=one'},
                    {'title': 'Two', 'url': 'https://www.youtube.com/watch?v=two'},
                ]
            self.host.last_command_response = '✅ Done'
            return True
        self.host._route_single_command = AsyncMock(side_effect=route)

    async def run_command(self, command, source='gtk'):
        return await self.executor.execute(self.host, command, source=source, allow_local_ai=False)

    async def test_youtube_search_select_and_next_without_model(self):
        await self.run_command('mở youtube rồi tìm bài về mạng rồi mở cái thứ nhất')
        self.host.open_video.assert_awaited_once_with(1)
        self.assertEqual(self.host._route_single_command.await_args.args[0], 'tìm youtube bài về mạng')
        await self.run_command('tiếp đi')
        self.assertEqual(self.host.open_video.await_args.args, (2,))

    async def test_context_never_crosses_channels(self):
        await self.run_command('mở youtube')
        self.assertFalse(await self.run_command('mở cái thứ hai', source='discord'))
        self.host.open_video.assert_not_awaited()

    async def test_changed_youtube_list_requires_refresh(self):
        await self.run_command('mở youtube')
        self.host.youtube_videos = [{'title': 'Other'}]
        self.assertFalse(await self.run_command('mở cái thứ hai'))
        self.host.open_video.assert_not_awaited()

    async def test_expired_context_cannot_open_result(self):
        self.executor = CommandExecutor(ttl=10, clock=lambda: 0)
        await self.run_command('mở youtube')
        self.executor.clock = lambda: 11
        self.assertFalse(await self.run_command('mở cái thứ nhất'))
        self.host.open_video.assert_not_awaited()

    async def test_new_task_clears_action_context(self):
        await self.run_command('mở youtube')
        await self.run_command('mở vscode')
        self.assertFalse(await self.run_command('mở cái thứ nhất'))

    async def test_continue_explanation_does_not_advance_background_video(self):
        await self.run_command('mở youtube')
        await self.run_command('mở cái thứ nhất')
        self.host.open_video.reset_mock()
        await self.run_command('Giải thích RAM là gì?')
        await self.run_command('tiếp đi')
        self.host.open_video.assert_not_awaited()
        self.assertEqual(self.host._route_single_command.await_args.args[0], 'tiếp đi')

    async def test_acknowledgement_preserves_selected_video_context(self):
        await self.run_command('mở youtube')
        await self.run_command('mở cái thứ nhất')
        self.host.open_video.reset_mock()
        await self.run_command('cảm ơn bạn nha')
        await self.run_command('tiếp đi')
        self.host.open_video.assert_awaited_once_with(2)

    async def test_ambiguous_reference_requires_number(self):
        await self.run_command('mở youtube')
        self.assertFalse(await self.run_command('mở cái đó'))
        self.assertIn('số mấy', self.host.last_command_response)

    async def test_unsafe_chain_is_rejected_before_any_action(self):
        await self.run_command('mở youtube rồi tắt máy')
        self.host._route_single_command.assert_not_awaited()
        self.assertIn('tối đa 4 bước', self.host.last_command_response)

    async def test_overlong_chain_is_rejected_before_any_action(self):
        await self.run_command(' rồi '.join(['mở youtube'] * 5))
        self.host._route_single_command.assert_not_awaited()

    async def test_failed_step_prevents_later_actions(self):
        async def fail(*args, **kwargs):
            self.host.last_command_response = '❌ Browser failed'
            return False
        self.host._route_single_command.side_effect = fail
        await self.run_command('mở youtube rồi mở cái thứ hai')
        self.host.open_video.assert_not_awaited()
        self.assertIn('Đã dừng', self.host.last_command_response)

    async def test_latest_file_search_checks_entire_scope_and_skips_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            root = home / 'Downloads'
            root.mkdir()
            old = root / 'NWC-old.docx'
            new = root / 'NWC-new.docx'
            old.write_text('old')
            new.write_text('new')
            os.utime(old, ns=(1, 1))
            os.utime(new, ns=(2, 2))
            with patch('jarvis_core.command_execution.Path.home', return_value=home):
                await self.run_command('tìm tài liệu NWC trong Downloads rồi mở bản mới nhất')
            self.host.open_filesystem_path.assert_called_once_with(new)
            new.unlink()
            await self.run_command('mở bản mới nhất')
            self.assertEqual(self.host.open_filesystem_path.call_args.args, (old,))

    async def test_file_open_uses_saved_path_not_global_result_from_other_channel(self):
        self.executor.remember('gtk', 'file', [{'path': '/home/saved.docx'}])
        self.host.file_search_results = [{'path': '/home/other.docx'}]
        await self.run_command('mở cái thứ nhất')
        self.host.open_filesystem_path.assert_called_once_with('/home/saved.docx')

    async def test_latest_rescans_truncated_search_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / 'report-old.txt'
            new = root / 'report-new.txt'
            old.write_text('old')
            new.write_text('new')
            os.utime(old, ns=(1, 1))
            os.utime(new, ns=(2, 2))
            self.executor.remember('gtk', 'file', [{'path': old}], root=root, query='report')
            await self.run_command('mở bản mới nhất')
            self.host.open_filesystem_path.assert_called_once_with(new)

    async def test_scoped_scan_limits_memory_but_keeps_newest_match(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for number in range(30):
                path = root / f'report-{number}.txt'
                path.write_text('data')
                os.utime(path, ns=(number + 1, number + 1))
            items = self.executor.search_scoped(self.host, root, 'report')
            self.assertEqual(len(items), 20)
            self.assertEqual(items[0]['path'].name, 'report-29.txt')

    async def test_reminder_text_containing_sequence_is_not_executed_as_workflow(self):
        text = 'nhắc tôi sau 5 phút đọc bài rồi nghỉ'
        await self.run_command(text)
        self.host._route_single_command.assert_awaited_once_with(text, source='gtk', allow_local_ai=False)

    async def test_duplicate_search_keeps_existing_handler(self):
        await self.run_command('tìm file trùng')
        self.host._route_single_command.assert_awaited_once()


class VerificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_url_checks_reject_foreign_hosts_and_credentials(self):
        for url in ['https://evil.example/watch?v=x', 'https://youtube.com.evil/watch?v=x',
                    'https://user@youtube.com/watch?v=x', 'http://youtube.com/watch?v=x']:
            self.assertIsNone(youtube_video_id(url))

    def host(self, state):
        return SimpleNamespace(find_youtube_page=AsyncMock(return_value=4),
                               evaluate_mcp_script=AsyncMock(return_value=object()),
                               _json_from_mcp_result=Mock(return_value=state))

    async def test_matching_url_without_loaded_video_is_not_success(self):
        host = self.host({'url': 'https://youtube.com/watch?v=x', 'video_id': 'old', 'ready': True})
        self.assertFalse(await verify_youtube_navigation(host, object(), 4,
            'https://youtube.com/watch?v=x', attempts=1))

    async def test_loaded_requested_video_is_verified(self):
        host = self.host({'url': 'https://youtube.com/watch?v=x', 'video_id': 'x', 'ready': True})
        self.assertTrue(await verify_youtube_navigation(host, object(), 4,
            'https://youtube.com/watch?v=x', attempts=1))

    async def test_changed_target_stops_verification_without_reading_foreign_page(self):
        host = self.host({})
        host.find_youtube_page.return_value = 7
        self.assertFalse(await verify_youtube_navigation(host, object(), 4,
            'https://youtube.com/watch?v=x', attempts=1))
        host.evaluate_mcp_script.assert_not_awaited()
