import os
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import jarvis
from jarvis_core.window_inventory import WindowInventory
from jarvis_core.window_manager import FileWindowManager
from jarvis_core.wake_alarm import WakeAlarm


class HealthTests(IsolatedAsyncioTestCase):
    async def test_vscode_aliases_do_not_need_ai(self):
        with patch.object(jarvis, "open_vscode") as launch:
            for text in ("mwor vscode", "mở visual studio code", "mở vs code"):
                await jarvis.route_command(text, allow_local_ai=False)
                launch.assert_called_once()
                launch.reset_mock()

    def test_native_code_tracks_only_new_profile_and_rechecks_title(self):
        inv = WindowInventory()
        mgr = FileWindowManager(inv)
        old = dict(pid=os.getpid(), sequence=1, wm_class="code_code",
                   app_id="", title="Jarvis - Visual Studio Code")
        new = dict(old, sequence=2)
        other = dict(old, sequence=3, title="Visual Studio Code")
        with patch.object(inv, "list_windows", side_effect=[
            [old], [old, other], [old, new, other],
            [dict(new, title="Private file")],
            [dict(new, title="Welcome - Jarvis - Visual Studio Code")], [old, other],
        ]), patch.object(inv, "_request", return_value={"ok": True}) as request:
            ids = mgr.snapshot_ids(native=True)
            self.assertTrue(mgr.track_opened_window("vscode", ids, allowed_classes={"code_code"}))
            self.assertFalse(mgr.close_last("vscode")[0])
            request.assert_not_called()
            self.assertTrue(mgr.close_last("vscode")[0])
            self.assertEqual(request.call_args.args[1]["sequence"], 2)

    def test_native_folder_cannot_fall_back_to_unrelated_x11_window(self):
        inv = WindowInventory()
        mgr = FileWindowManager(inv)
        with patch.object(inv, "list_windows", side_effect=[[], None]), patch.object(
            mgr, "list_windows"
        ) as x11:
            ids = mgr.snapshot_ids(native=True)
            self.assertFalse(mgr.track_opened_path("/tmp", ids, timeout=.01))
            self.assertFalse(mgr.close_new_window(ids, expected_pid=1))
            x11.assert_not_called()

    async def test_history_retries_when_dns_returns(self):
        alarm = WakeAlarm()
        channel = Mock(id=7)
        with patch.object(alarm, "_read_history", side_effect=[OSError(), None]) as read, \
             patch("jarvis_core.wake_alarm.asyncio.sleep", new=AsyncMock()) as sleep:
            await alarm.recover(channel, 1, 2, 7)
            self.assertEqual(read.await_count, 2)
            sleep.assert_awaited_once_with(2)

    async def test_disabled_voice_skips_join(self):
        client = Mock()
        client.event = lambda f: setattr(client, f.__name__, f)
        async def startup(*args, **kwargs):
            await client.on_ready()
        client.start = AsyncMock(side_effect=startup)
        client.close = AsyncMock()
        with patch.dict(os.environ, {"DISCORD_VOICE_ENABLED":"0", "DISCORD_USER_ID":"1", "DISCORD_CHANNEL_ID":"2",
                                     "DISCORD_TOKEN":"test", "DISCORD_VOICE_CHANNEL_ID":"42"}), \
             patch.object(jarvis.discord, "Client", return_value=client), \
             patch.object(jarvis, "discord_client", None), \
             patch.object(jarvis, "recover_esp_alarm", new=AsyncMock()):
            await jarvis.start_discord_bot()
            client.start.assert_awaited_once()
            client.get_channel.assert_not_called()

    async def test_telex_github_is_direct_and_scoped(self):
        from jarvis_core.dialogue import normalize_request
        with patch.object(jarvis, "open_chrome", return_value=True) as launch, \
             patch.object(jarvis, "run_ai", new=AsyncMock()) as ai:
            for phrase in ("mwr github", "mwor github", "mở github"):
                await jarvis.route_command(phrase)
                launch.assert_called_once_with(jarvis.STUDY_PROFILE, "https://github.com/")
                launch.reset_mock()
            ai.assert_not_awaited()
        for phrase in ("mwr tắt pc", "đừng mwr github", "ghi nhớ mwr github"):
            self.assertEqual(normalize_request(phrase), phrase)

    def test_github_homepage_title_and_profile(self):
        from jarvis_core.window_manager import ChromeWindowManager
        mgr = ChromeWindowManager()
        window = {"id": "0x3", "title": "GitHub · Change is constant. · GitHub",
                  "class": "github.com.Google-chrome"}
        with patch.object(mgr, "list_windows", return_value=[window]), \
             patch.object(mgr, "_window_pid", return_value=os.getpid()), \
             patch.object(mgr, "_process_has_profile", side_effect=lambda pid, p: p == "Profile 1"):
            self.assertFalse(mgr.track_profile_window("Default", set(), .01, "github"))
            self.assertFalse(mgr.track_profile_window("Profile 1", {"0x3"}, .01, "github"))
            self.assertTrue(mgr.track_profile_window("Profile 1", set(), 1, "github"))
            self.assertEqual(mgr.site_windows[("Profile 1", "github")]["title"], window["title"])
            window["title"] = "Feed"
            with patch("jarvis_core.window_manager.subprocess.run") as run:
                self.assertFalse(mgr.close_site_window("Profile 1", "github", "GitHub")[0])
                run.assert_not_called()
            self.assertFalse(mgr.track_profile_window("Profile 1", set(), .01, "github"))

    def test_daily_doc_install_requires_local_url(self):
        key = "JARVIS_DAILY_DOC_URL"
        url = "https://docs.google.com/document/d/example/edit?hl=vi&tab=t.0"
        with patch.dict(os.environ, {key: url}):
            self.assertIn(url, jarvis.windows_daily_doc.installation_script())
        with patch.dict(os.environ, {key: url + "';exit"}):
            with self.assertRaises(ValueError):
                jarvis.windows_daily_doc.installation_script()

    def test_slow_github_launch_does_not_claim_close_ownership(self):
        from jarvis_core.window_manager import ChromeWindowManager
        mgr = ChromeWindowManager()
        window = {"id": "0x5", "title": "github.com_/", "class": "github.com.Google-chrome"}
        with patch.object(mgr, "list_windows", return_value=[window]), \
             patch.object(mgr, "_window_pid", return_value=678), \
             patch.object(mgr, "_process_has_profile", return_value=True):
            self.assertTrue(mgr.github_launch_visible("Profile 1", set(), 678))
            self.assertFalse(mgr.github_launch_visible("Profile 1", set(), 987))
            self.assertFalse(mgr.github_launch_visible("Profile 1", {"0x5"}, 678))
            self.assertEqual(mgr.site_windows, {})
