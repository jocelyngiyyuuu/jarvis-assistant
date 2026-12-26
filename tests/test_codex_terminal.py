import unittest
import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace

import jarvis
from jarvis_core.codex_terminal import (
    parse_codex_request, parse_codex_control, codex_argv, CodexSession, cleanup_codex_screenshots,
)
from jarvis_core.command_execution import CommandExecutor
from jarvis_core.security import classify_remote_command


class CodexTerminalTests(unittest.IsolatedAsyncioTestCase):
    def test_aliases_and_original_task(self):
        task = 'Sửa Jarvis rồi chạy test; giữ "Tiếng Việt" nhé.'
        for prefix in ('mở terminal bật codex để ', 'mwor terminal bật codex đề ',
                       'mở terminal rồi chạy Codex để ', 'bật codex: ',
                       'Jarvis ơi mở Codex để '):
            self.assertEqual(parse_codex_request(prefix + task), task)
            self.assertEqual(classify_remote_command(prefix + task), 'normal')
        self.assertEqual(parse_codex_request('mở codex'), '')
        self.assertEqual(classify_remote_command('bạn có thể mở codex để sửa lỗi'), 'normal')
        self.assertEqual(classify_remote_command('giúp tôi mở codex để sửa lỗi'), 'normal')

    def test_discussion_and_other_apps_do_not_launch(self):
        for text in ('đừng mở codex', 'cách mở terminal bật codex để sửa lỗi',
                     'mở terminal', 'mở codex giả', '"mở codex"',
                     'nếu mở codex để sửa lỗi', 'mở codexx'):
            self.assertIsNone(parse_codex_request(text), text)

    def test_prompt_is_one_literal_argument_even_with_shell_syntax(self):
        prompt = '--help; $(touch /tmp/unwanted) `id`\nSửa lỗi'
        argv = codex_argv('/bin/codex', '/tmp/project', prompt)
        self.assertEqual(argv[-2:], ['--', prompt])
        self.assertIn('workspace-write', argv)
        self.assertEqual(argv[argv.index('--ask-for-approval') + 1], 'never')
        self.assertNotIn('--dangerously-bypass-approvals-and-sandbox', argv)

    async def test_workflow_never_splits_or_strips_codex_task(self):
        text = 'mở terminal bật codex để sửa lỗi rồi kiểm tra, không mở Chrome nhé.'
        host = SimpleNamespace(_route_single_command=AsyncMock(return_value=True))
        await CommandExecutor().execute(host, text, source='discord', allow_local_ai=False)
        host._route_single_command.assert_awaited_once_with(
            text, source='discord', allow_local_ai=False)

    async def test_route_passes_task_without_model_or_other_actions(self):
        with patch.object(jarvis, 'open_codex_terminal', return_value=True) as launch:
            self.assertTrue(await jarvis.route_command(
                'mở terminal bật codex để sửa lỗi rồi test, không tắt PC nhé.',
                allow_local_ai=False, source='discord'))
        launch.assert_called_once_with('sửa lỗi rồi test, không tắt PC nhé.')

    def test_launcher_reports_only_launch_and_missing_cli(self):
        with patch.object(jarvis.shutil, 'which', return_value='/bin/codex'), \
             patch.object(jarvis, 'CODEX_SESSION') as session, \
             patch.object(jarvis, 'wake_screen'), \
             patch.object(jarvis.time, 'sleep'), \
             patch.object(jarvis, 'capture_codex_screenshot', return_value='/tmp/screenshot.png'), \
             patch.object(jarvis, 'open_terminal', return_value=True) as terminal:
            session.start.return_value = True
            session.attach_argv.return_value = ['screen', '-x', 'managed-session']
            jarvis.open_codex_terminal('Sửa lỗi')
        session.start.assert_called_once()
        self.assertEqual(session.start.call_args.args[-1], 'Sửa lỗi')
        self.assertEqual(terminal.call_args.kwargs['command_argv'], ['screen', '-x', 'managed-session'])
        self.assertIn('codex:', jarvis.last_command_response)
        self.assertEqual(jarvis.last_response_attachment, '/tmp/screenshot.png')
        with patch.object(jarvis.shutil, 'which', return_value=None), \
             patch.object(jarvis.os, 'access', return_value=False), \
             patch.object(jarvis, 'open_terminal') as terminal:
            jarvis.open_codex_terminal('Sửa lỗi')
        terminal.assert_not_called()
        self.assertIn('Không tìm thấy Codex', jarvis.last_command_response)

    def test_terminal_passes_argv_without_shell(self):
        process = Mock()
        with patch.object(jarvis, '_refresh_graphical_environment'), \
             patch.object(jarvis.FILE_WINDOWS, 'snapshot_ids', return_value=set()), \
             patch.object(jarvis.FILE_WINDOWS, 'track_opened_window', return_value=True), \
             patch.object(jarvis.shutil, 'which', return_value='/usr/bin/gnome-terminal'), \
             patch.object(jarvis.subprocess, 'Popen', return_value=process) as popen:
            self.assertTrue(jarvis.open_terminal(
                command_argv=['/bin/codex', '--', 'Sửa; $(id)'], working_directory=Path('/tmp')))
        self.assertEqual(popen.call_args.args[0][-4:], ['--', '/bin/codex', '--', 'Sửa; $(id)'])
        self.assertEqual(popen.call_args.kwargs['cwd'], '/tmp')
        self.assertNotIn('shell', popen.call_args.kwargs)

    def test_controls_preserve_payload_and_run_without_confirmation(self):
        text = 'Sửa lỗi rồi test; giữ Tiếng Việt nhé.\nKhông đóng Chrome.'
        self.assertEqual(parse_codex_control('nhập codex: ' + text), ('send', text))
        self.assertEqual(classify_remote_command('nhập codex: ' + text), 'normal')
        self.assertEqual(classify_remote_command('codex nhấn Enter'), 'normal')
        self.assertEqual(classify_remote_command('xem codex'), 'sensitive')
        self.assertEqual(parse_codex_control('codex: /model'), ('send', '/model'))
        self.assertEqual(parse_codex_control('codex: /help'), ('send', '/help'))
        self.assertEqual(parse_codex_control('tắt codex'), ('close', ''))
        self.assertEqual(classify_remote_command('codex: sửa lỗi'), 'normal')
        self.assertEqual(classify_remote_command('tắt codex'), 'normal')
        for text in ['đừng nhập codex: sửa lỗi', 'cách xem codex', 'codex nhấn ctrl+d']:
            self.assertIsNone(parse_codex_control(text))

    async def test_followup_never_runs_other_commands_or_strips_payload(self):
        text = 'nhập codex: sửa lỗi rồi test nhé.'
        with patch.object(jarvis, 'control_codex_terminal', return_value=True) as control:
            await jarvis.route_command(text, source='discord', allow_local_ai=False)
        control.assert_called_once_with('send', 'sửa lỗi rồi test nhé.')

    def test_session_rejects_input_when_codex_has_exited(self):
        session = CodexSession('/tmp/jarvis-codex-unit-test')
        with patch.object(session, '_session', return_value=None), \
             patch.object(session, '_run') as run:
            with self.assertRaisesRegex(OSError, 'Chưa có phiên'):
                session.send('Sửa lỗi')
        run.assert_not_called()

    def test_session_rejects_control_injection(self):
        session = CodexSession('/tmp/jarvis-codex-unit-test')
        for text in ['\x03rm -rf /', 'hello\rcommand', '\x1b[A', '', 'a' * 12001]:
            with self.assertRaises(ValueError):
                session.send(text)

    def test_plain_input_and_slash_commands_are_literal_and_submitted(self):
        session = CodexSession()
        for prompt in ['/model', 'Sửa lỗi; $(id) rồi kiểm tra nhé.']:
            with patch.object(session, '_require', return_value='jarvis-codex:0.0'), \
                 patch.object(session, '_run') as run, patch('jarvis_core.codex_terminal.time.sleep'):
                session.send(prompt)
            self.assertEqual(run.call_args_list[0].args,
                             ('send-keys', '-t', 'jarvis-codex:0.0', '-l', '--', prompt))
            self.assertEqual(run.call_args_list[-1].args[-1], 'Enter')

    def test_cleanup_deletes_only_expired_codex_images(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / 'codex-screen-old.png'
            recent = root / 'codex-screen-new.png'
            other = root / 'screen-old.png'
            link = root / 'codex-screen-symlink.png'
            for path in [old, recent, other]:
                path.write_bytes(b'image')
            os.utime(old, (100, 100)); os.utime(other, (100, 100))
            os.utime(recent, (1900, 1900)); link.symlink_to(other)
            self.assertEqual(cleanup_codex_screenshots(root, now=2000), 1)
            self.assertFalse(old.exists())
            self.assertTrue(recent.exists()); self.assertTrue(other.exists()); self.assertTrue(link.is_symlink())

    def test_session_will_not_type_into_an_unrelated_shell(self):
        session = CodexSession()
        with patch.object(session, '_run', return_value=SimpleNamespace(
                returncode=0, stdout=f'{os.getpid()} 0')):
            self.assertIsNone(session._session())

    async def test_discord_confirmation_sends_the_opening_screenshot(self):
        view = jarvis.DiscordDangerConfirmationView('mở codex', 42, 22)
        interaction = SimpleNamespace(user=SimpleNamespace(id=42), channel_id=22,
            response=SimpleNamespace(edit_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()))
        async def route(*args, **kwargs):
            jarvis.set_command_response('Đã mở Codex', attachment_path='/private/screenshot.png')
        self.enterContext(patch.object(jarvis.CORE.security, 'settings', return_value={
            'discord_enabled': True, 'dangerous_enabled': True}))
        with patch.object(jarvis, 'route_command', side_effect=route), \
             patch.object(jarvis, 'safe_response_attachment', return_value=Path('/private/screenshot.png')), \
             patch.object(jarvis.discord, 'File', return_value='screenshot-file'), \
             patch.object(jarvis.CORE.security, 'audit'), \
             patch.object(jarvis.CORE.conversation, 'add'):
            await view.confirm.callback(interaction)
        interaction.followup.send.assert_awaited_once_with(
            'Đã mở Codex', file='screenshot-file', ephemeral=True)

    async def test_discord_codex_runs_immediately_without_confirmation_view(self):
        channel = SimpleNamespace(id=22, send=AsyncMock())
        async def route(*args, **kwargs):
            jarvis.set_command_response('Đã nhập yêu cầu vào Codex')
        with patch.object(jarvis, 'route_command', side_effect=route) as routed, \
             patch.object(jarvis, 'speak_on_ubuntu_and_discord', new=AsyncMock()), \
             patch.object(jarvis.CORE.security, 'audit'), \
             patch.object(jarvis.CORE.conversation, 'add'), \
             patch.object(jarvis.CORE.security, 'settings', return_value={
                 'discord_enabled': True, 'dangerous_enabled': False}):
            self.assertTrue(await jarvis.handle_discord_spoken_command(
                'codex: kiểm tra lỗi rồi chạy test', channel, owner_id=42))
        routed.assert_awaited_once()
        channel.send.assert_awaited_once_with('Đã nhập yêu cầu vào Codex')
