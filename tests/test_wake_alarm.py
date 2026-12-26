import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from jarvis_core import wake_alarm as alarm


class AlarmTests(IsolatedAsyncioTestCase):
    def test_discord_fan_handover(self):
        for flag in ("0", "1"):
            with patch.dict(alarm.os.environ, ESP32_DISCORD_FAN_ENABLED=flag):
                for text in (" BẬT QUẠT ", "mở quạt", "TẮT QUẠT", "bat quat", "mo quat", "tat quat",
                             " QUAY QUẠT ", "quay quat", "tắt quạt lúc 9h", "tắt quạt sau 20p"):
                    self.assertEqual(alarm.esp_command(text), flag == "1")
                for text in ("quay quạt lúc 9h", "bật quạt 2", "tắt pc", "tắt báo thức"):
                    self.assertFalse(alarm.esp_command(text))
                self.assertTrue(alarm.esp_command("bật"))

    def test_discord_ac_handover(self):
        for flag in ("0", "1"):
            with patch.dict(alarm.os.environ, ESP32_DISCORD_AC_ENABLED=flag):
                for text in (" BẬT MÁY LẠNH ", "tắt máy lạnh", "bat may lanh", "tat may lanh",
                             "BẬT TURBO", "tắt turbo", "bat turbo", "tat turbo",
                             "bật máy lạnh turbo", "bat may lanh turbo", "bật máy lạnh 25 độ",
                             "tắt máy lạnh lúc 9h", "hủy lịch tắt máy lạnh", "máy lạnh 24 độ",
                             "máy lạnh bao nhiêu độ?", "TĂNG 1 ĐỘ", "giảm 2 độ", "may lanh 23 do"):
                    self.assertEqual(alarm.esp_command(text), flag == "1")
                for text in ("tắt", "tắt pc", "máy lạnh 24 độ và tắt pc", "tăng 1 độ sáng"):
                    self.assertFalse(alarm.esp_command(text))

    def test_device_schedules(self):
        with patch.dict(alarm.os.environ, ESP32_DISCORD_FAN_ENABLED="1", ESP32_DISCORD_AC_ENABLED="1"):
            for text in ("BẬT QUẠT SAU 30 PHÚT", "bật máy lạnh lúc 19:30",
                         "bật quạt và máy lạnh sau 1h30", "bật quạt/máy lạnh lúc 8h",
                         "lịch quạt", "hủy lịch bật máy lạnh", "bat quat sau 15p"):
                self.assertTrue(alarm.esp_command(text), text)
            alarm.os.environ["ESP32_DISCORD_AC_ENABLED"] = "0"
            self.assertFalse(alarm.esp_command("bật quạt và máy lạnh sau 5p"))
            self.assertTrue(alarm.esp_command("bật quạt sau 5p"))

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

    async def test_cancel_pending_across_restart(self):
        ack = Mock(content="⏰ ESP32 sẽ mở máy <t:1800000000:F> và bật báo thức YouTube trên Ubuntu, loa 100%.",
                   webhook_id=None, edited_at=None)
        ack.author.id = 5
        async def history(limit):
            yield ack
        channel = Mock(id=7, history=history)
        with TemporaryDirectory() as d, patch.object(alarm, "STATE", Path(d)/"last"), \
             patch.object(alarm, "SKIP", Path(d)/"skip"), \
             patch.object(alarm.time, "time", return_value=1799999500) as clock, \
             patch.object(alarm, "play", AsyncMock()) as play:
            runner = alarm.WakeAlarm()
            self.assertIsNone(await runner.skip_scheduled(channel, 5, 9))
            self.assertTrue(await runner.skip_scheduled(channel, 5, 7))
            clock.return_value = 1800000001
            ack.content = "⏰ Báo thức Ubuntu · <t:1800000000:T>"
            ack.channel = channel
            fresh = alarm.WakeAlarm()
            fresh.accept(ack, 5, 7)
            self.assertIsNone(fresh.task)
            clock.return_value += 86400
            ack.content = "⏰ Báo thức Ubuntu · <t:1800086400:T>"
            fresh.accept(ack, 5, 7)
            await fresh.task
            play.assert_awaited_once()

    async def test_stop_from_gtk(self):
        import jarvis
        with patch.object(jarvis.wake_alarm, "stop", AsyncMock(return_value=True)):
            self.assertTrue(await jarvis.route_command("tắt báo thức", source="gtk", allow_local_ai=False))
            self.assertIn("Đã tắt chuông", jarvis.last_command_response)
