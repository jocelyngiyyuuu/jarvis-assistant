import base64
import gzip
import json
import re
import subprocess
import unittest
from unittest.mock import AsyncMock, Mock, patch

import jarvis
from jarvis_core.windows_youtube import (
    build_pc_youtube_command, control_pc_youtube, parse_pc_youtube_command,
)


class WindowsYouTubeTests(unittest.IsolatedAsyncioTestCase):
    def test_pc_target_and_aliases(self):
        for command in ('tạm dừng video youtube pc', 'tắt video ytb pc',
                        'dừng youtube trên PC', 'pause youtube windows', 'dừng video pc'):
            self.assertIs(parse_pc_youtube_command(command), False, command)
        self.assertIs(parse_pc_youtube_command('phát tiếp youtube pc'), True)
        for command in ('dừng video', 'tắt youtube', 'không tắt youtube pc',
                        'tắt pc', 'tạm dừng youtube pc rồi tắt máy'):
            self.assertIsNone(parse_pc_youtube_command(command), command)

    async def test_original_command_dispatches_to_pc_without_ai_or_local_browser(self):
        for command in ('tạm dừng video youtube pc', 'tắt video ytb pc'):
            with patch.object(jarvis.asyncio, 'to_thread', AsyncMock(return_value={})) as remote, \
                 patch.object(jarvis, 'control_youtube_playback', AsyncMock()) as local, \
                 patch.object(jarvis, 'run_ai', AsyncMock()) as ai:
                self.assertTrue(await jarvis.route_command(command))
                remote.assert_awaited_once_with(jarvis.control_pc_youtube, False, jarvis.PC_SSH_USER, jarvis.PC_SSH_HOST)
                local.assert_not_called()
                ai.assert_not_called()
                self.assertIn('đã xác minh', jarvis.last_command_response)

    async def test_remote_failure_never_claims_success_or_uses_ai(self):
        with patch.object(jarvis.asyncio, 'to_thread', AsyncMock(side_effect=OSError('not reachable'))), \
             patch.object(jarvis, 'run_ai', AsyncMock()) as ai:
            await jarvis.route_command('tạm dừng video youtube pc')
            ai.assert_not_called()
            self.assertTrue(jarvis.last_command_response.startswith('❌'))
            self.assertNotIn('Đã tạm dừng', jarvis.last_command_response)

    async def test_negated_request_does_not_control_pc(self):
        with patch.object(jarvis, 'control_pc_youtube') as remote:
            await jarvis.route_command('không tắt youtube pc', allow_local_ai=False)
            remote.assert_not_called()

    def test_ssh_success_requires_verified_state_and_youtube_url(self):
        valid = {'ok': True, 'paused': True, 'url': 'https://www.youtube.com/watch?v=abc'}
        invalid = [dict(valid, paused=False), dict(valid, paused=1),
                   dict(valid, ok='true'), dict(valid, url='https://youtube.com.evil/'),
                   {}, [], None]
        for index, state in enumerate([valid, *invalid]):
            with patch('jarvis_core.windows_youtube.subprocess.run', return_value=Mock(
                returncode=0, stdout=json.dumps(state)
            )) as run:
                if index == 0:
                    self.assertEqual(control_pc_youtube(False, 'USER', 'pc.local'), valid)
                    self.assertIn('USER@pc.local', run.call_args.args[0])
                else:
                    with self.assertRaises(OSError):
                        control_pc_youtube(False, 'USER', 'pc.local')

    def test_ssh_failure_and_invalid_output(self):
        for result in (Mock(returncode=255, stdout=''),
                       Mock(returncode=0, stdout='not JSON')):
            with patch('jarvis_core.windows_youtube.subprocess.run', return_value=result):
                with self.assertRaises(OSError):
                    control_pc_youtube(False, 'USER', 'pc.local')
        with patch('jarvis_core.windows_youtube.subprocess.run',
                   side_effect=subprocess.TimeoutExpired('ssh', 40)):
            with self.assertRaises(OSError):
                control_pc_youtube(False, 'USER', 'pc.local')

    def test_invalid_config_never_executes(self):
        with patch('jarvis_core.windows_youtube.subprocess.run') as run:
            with self.assertRaises(ValueError):
                control_pc_youtube(False, 'USER', 'pc;shutdown')
            run.assert_not_called()

    def test_payload_ownership_url_and_postcondition_checks(self):
        for should_play in (False, True):
            command = build_pc_youtube_command(should_play)
            self.assertLess(len(' '.join(command)), 8191)
            payload = re.search(r"FromBase64String\('([^']+)'\)", command[-1])[1]
            script = gzip.decompress(base64.b64decode(payload)).decode()
            self.assertIn('GetOwner', script)
            self.assertIn('$env:USERDOMAIN', script)
            self.assertIn('--user-data-dir', script)
            self.assertEqual(script.count('    Assert-Owner'), 2)
            self.assertIn('location.href !== expected', script)
            self.assertIn('v.paused === !shouldPlay', script)
            self.assertIn('EndOfMessage', script)
            self.assertIn("Replace('__PLAY__', '" + str(should_play).lower() + "')", script)
            self.assertNotIn('SendKeys', script)
            self.assertNotIn('Stop-Process', script)
