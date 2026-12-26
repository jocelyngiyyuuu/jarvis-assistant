import runpy
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
import jarvis


class PairTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(jarvis, "PC_SSH_USER", "test"))
        self.enterContext(patch.object(jarvis, "PC_SSH_HOST", "192.0.2.2"))

    def test_owner_channel_and_exact_message(self):
        for text, action in [('tắt', 'suspend'), ('TẮT', 'suspend'), ('tắt pc', 'suspend'), ('tắt PC, Ubuntu', 'poweroff')]:
            self.assertEqual(jarvis.classify_remote_command(text), 'confirm')
            parse = jarvis.discord_pair_action
            self.assertEqual(parse(text, text, 1, 2, 1, 2), action)
            self.assertIsNone(parse(text, text, 3, 2, 1, 2))
            self.assertIsNone(parse(text, text, 1, 3, 1, 2))
            self.assertIsNone(parse(text, 'tắt quạt', 1, 2, 1, 2))
            self.assertFalse(jarvis.esp_command(text))
        for other in ('tat', 'tắt quạt', 'tắt báo thức', 'tắt!', 'tắt sau 5p'):
            self.assertIsNone(parse(other, other, 1, 2, 1, 2))
            self.assertIsNone(parse(other, 'tắt', 1, 2, 1, 2))
        self.assertIsNone(parse('tắt pc sau 5p', 'tắt pc sau 5p', 1, 2, 1, 2))

    async def test_actions(self):
        for action in ('suspend', 'poweroff'):
            with patch.object(jarvis.subprocess, 'run', return_value=Mock(returncode=0)) as run:
                await jarvis.discord_shutdown_pair(AsyncMock(), action)
                self.assertEqual(run.call_count, 2)
                self.assertIn('Jarvis-Discord-local-action', run.call_args_list[0].args[0][-1])
                self.assertEqual(run.call_args.args[0][-1], action)

    async def test_failure_leaves_ubuntu_running(self):
        with patch.object(jarvis.subprocess, 'run', return_value=Mock(returncode=1, stderr='Connection timed out')) as run, patch.object(jarvis, 'send_reliable_wake_on_lan') as wake:
            await jarvis.discord_shutdown_pair(AsyncMock(), 'poweroff')
            run.assert_called_once()
            wake.assert_not_called()

    async def test_manual_windows_shutdown(self):
        watcher = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/pc-follow-shutdown.py'))
        process = Mock()
        process.stdout.readline = AsyncMock(side_effect=[b'JARVIS_SHUTDOWN', b''])
        with patch.dict(watcher['monitor_connection'].__globals__, {
            'deskflow_connected': Mock(side_effect=[True, False, False]),
            'windows_ssh_listening': Mock(return_value=False),
            'DISCONNECT_SECONDS': 0,
        }), patch('subprocess.run', return_value=Mock(returncode=0)) as run:
            await watcher['monitor_connection'](process, '192.0.2.1')
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-1], 'suspend')
