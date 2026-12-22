import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from jarvis_core import wake_alarm as alarm


class AlarmTests(IsolatedAsyncioTestCase):
    def test_commands(self):
        for text in ["Mở máy lúc 9h30 và bật báo thức", "bật lúc 8h", "hủy lịch bật", "lịch bật"]:
            self.assertTrue(alarm.esp_command(text))
        self.assertFalse(alarm.esp_command("tắt pc"))
        self.assertFalse(alarm.esp_command("tắt báo thức"))

    async def test_accept_once(self):
        m = Mock(content="⏰ Báo thức Ubuntu · <t:1800000000:T>", webhook_id=None, edited_at=None)
        m.author.id = 5
        m.channel.id = 7
        runner = alarm.WakeAlarm()
        with TemporaryDirectory() as d, patch.object(alarm, "STATE", Path(d)/"last"), \
             patch.object(alarm.time, "time", return_value=1800000001) as clock, \
             patch.object(alarm, "play", AsyncMock()) as play:
            runner.accept(m, 4, 7)
            runner.accept(m, 5, 8)
            clock.return_value += 190
            runner.accept(m, 5, 7)
            self.assertIsNone(runner.task)
            clock.return_value -= 190
            runner.accept(m, 5, 7)
            await runner.task
            runner.accept(m, 5, 7)
            play.assert_awaited_once()

    async def test_stop_restores_volume_and_mute(self):
        ready = asyncio.Event()
        async def video():
            ready.set()
            await asyncio.Event().wait()
        runner = alarm.WakeAlarm()
        with patch.object(alarm, "volume_snapshot", return_value=("speaker", ["24000","25000"], True)), \
             patch.object(alarm, "pactl") as pactl, patch.object(alarm, "youtube", video):
            runner.task = asyncio.create_task(alarm.play())
            await ready.wait()
            self.assertTrue(await runner.stop())
            self.assertFalse(await runner.stop())
            self.assertEqual([c.args for c in pactl.call_args_list], [
                ("set-sink-volume","speaker","100%"), ("set-sink-mute","speaker","0"),
                ("set-sink-mute","speaker","1"), ("set-sink-volume","speaker","24000","25000")])

    async def test_locked_then_unlocked(self):
        with patch.object(alarm, "screen_locked", return_value=True), \
             patch.object(alarm, "play_window", AsyncMock(return_value=True)) as player:
            await alarm.youtube()
            self.assertEqual([c.args[1] for c in player.await_args_list], [True])

    async def test_stop_during_locked_playback(self):
        ready = asyncio.Event()
        stopped = asyncio.Event()
        async def bell():
            ready.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
        browser = Mock()
        browser.chromium.launch = AsyncMock(side_effect=lambda **kwargs: None)
        async def pending_launch(**kwargs):
            self.assertTrue(kwargs["headless"])
            self.assertIn("--mute-audio", kwargs["ignore_default_args"])
            await asyncio.Event().wait()
        browser.chromium.launch.side_effect = pending_launch
        runner = alarm.WakeAlarm()
        with patch.object(alarm, "fallback", bell):
            runner.task = asyncio.create_task(alarm.play_window(browser, True))
            await asyncio.wait_for(ready.wait(), 2)
            await runner.handle_unlock()
            self.assertTrue(stopped.is_set())

    async def test_unlock_stops_fallback_and_restores_volume(self):
        ready = asyncio.Event()
        async def ring():
            ready.set()
            await asyncio.Event().wait()
        runner = alarm.WakeAlarm()
        with patch.object(alarm, "volume_snapshot", return_value=("speaker", ["22000"], False)), \
             patch.object(alarm, "pactl") as mixer, patch.object(alarm, "fallback", ring), \
             patch.object(alarm, "youtube", AsyncMock(side_effect=RuntimeError("no video"))):
            runner.task = asyncio.create_task(alarm.play())
            await asyncio.wait_for(ready.wait(), 2)
            await runner.handle_unlock()
            self.assertTrue(runner.task.done())
            mixer.assert_called_with("set-sink-volume", "speaker", "22000")

    async def test_late_alarm_after_unlock(self):
        runner = alarm.WakeAlarm()
        m = Mock(content="⏰ Báo thức Ubuntu · <t:1800000000:T>", webhook_id=None, edited_at=None)
        m.author.id = 5
        m.channel.id = 7
        with TemporaryDirectory() as d, patch.object(alarm, "STATE", Path(d)/"last"), \
             patch.object(alarm.time, "time", return_value=1800000010), \
             patch.object(alarm, "play", AsyncMock()) as play:
            await runner.handle_unlock()
            runner.accept(m, 5, 7)
            self.assertIsNone(runner.task)
            play.assert_not_called()
