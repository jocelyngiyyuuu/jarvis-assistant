import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from jarvis_core import resume


class ResumeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Unit tests must never restart the desktop client.
        guard = patch.object(resume, 'refresh_deskflow', AsyncMock())
        self.refresh = guard.start()
        self.addCleanup(guard.stop)

    async def test_actual_signal_format_and_duplicate_events(self):
        line = b'/org/freedesktop/login1: org.freedesktop.login1.Manager.PrepareForSleep '
        handler = AsyncMock()
        async def stream():
            yield b'The name org.freedesktop.login1 is owned by :1.1'
            yield b'org.freedesktop.login1.Manager.PrepareForShutdown (false,)'
            yield line + b'(true,)'
            await asyncio.sleep(0)
            handler.assert_not_awaited()
            for _ in range(2):
                yield line + b'(false,)'
                await asyncio.sleep(0)
            handler.assert_awaited_once()
            yield line + b'(true,)'
            yield line + b'(false,)'
            await asyncio.sleep(0)
        with patch.object(resume, 'after_resume', handler), patch.object(resume, 'record_resume') as record:
            await resume.consume_events(stream(), Mock(), AsyncMock())
        self.assertEqual(handler.await_count, 2)
        self.assertEqual(record.call_count, 2)

    async def test_retry_network_and_notify_once(self):
        channel = AsyncMock()
        channel.send.side_effect = [OSError(), None]
        lookup = AsyncMock(side_effect=[None, channel, channel])
        wol = Mock(side_effect=[OSError(), 3, 3, 3, 3, 3])
        with patch.object(asyncio, 'sleep', AsyncMock()):
            await resume.after_resume(wol, lookup)
        self.assertEqual(wol.call_count, 6)
        self.refresh.assert_awaited_once()
        self.assertEqual(lookup.await_count, 3)
        self.assertEqual(channel.send.await_count, 2)
        channel.send.assert_awaited_with("🟢 Ubuntu đã bật máy.")

    async def test_wake_without_discord(self):
        wol = Mock(return_value=3)
        with patch.object(asyncio, 'sleep', AsyncMock()):
            await resume.after_resume(wol, AsyncMock(return_value=None))
        self.assertEqual(wol.call_count, 5)

    async def test_discord_without_wol(self):
        channel = AsyncMock()
        with patch.object(asyncio, 'sleep', AsyncMock()):
            await resume.after_resume(Mock(side_effect=ValueError()), AsyncMock(return_value=channel))
        channel.send.assert_awaited_once()

    def test_broadcast_over_both_links(self):
        import jarvis
        links = '[{"ifname":"eth0","addr_info":[{"broadcast":"192.0.2.255"}]},' \
                '{"ifname":"wifi","addr_info":[{"broadcast":"192.0.2.255"}]}]'
        with patch.object(jarvis, 'WOL_BROADCAST', '192.0.2.255'), \
             patch.object(jarvis.subprocess, 'check_output', return_value=links), \
             patch.object(jarvis, 'send_wake_on_lan', return_value=3) as send:
            self.assertEqual(jarvis.send_resume_wol(), 6)
            self.assertEqual([x.kwargs['interface'] for x in send.call_args_list], ['eth0', 'wifi'])
