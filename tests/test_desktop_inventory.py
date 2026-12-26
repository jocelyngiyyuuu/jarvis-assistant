import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import jarvis
from jarvis_core.tab_inventory import TabInventory
from jarvis_core.window_inventory import WindowInventory, is_protected_window


class WindowInventoryTests(unittest.TestCase):
    def test_protects_jarvis_and_terminal_by_application_identity(self):
        self.assertTrue(is_protected_window({
            "wm_class": "com.jarvis.Assistant", "app_id": ""}))
        self.assertTrue(is_protected_window({
            "wm_class": "org.gnome.Terminal", "app_id": ""}))
        self.assertTrue(is_protected_window({
            "wm_class": "org.gnome.Ptyxis", "app_id": "org.gnome.Ptyxis"}))
        self.assertFalse(is_protected_window({
            "wm_class": "google-chrome.Google-chrome", "app_id": ""}))

    def test_changed_title_keeps_same_window_identity(self):
        inventory = WindowInventory()
        old = {"sequence": 8, "pid": 123, "title": "Old", "wm_class": "code.Code", "app_id": ""}
        new = {**old, "title": "New"}
        with patch.object(inventory, "list_windows", side_effect=[[new], []]), patch.object(
            inventory, "_request", return_value={"ok": True}
        ) as request:
            self.assertTrue(inventory.close_window(old))
        request.assert_called_once_with("close", new)

    def test_changed_application_identity_is_not_closed(self):
        inventory = WindowInventory()
        old = {"sequence": 8, "pid": 123, "title": "Old", "wm_class": "code.Code", "app_id": ""}
        changed = {**old, "wm_class": "other.App"}
        with patch.object(inventory, "list_windows", return_value=[changed]), patch.object(
            inventory, "_request"
        ) as request:
            self.assertFalse(inventory.close_window(old))
        request.assert_not_called()

    def test_chrome_profile_must_be_verified(self):
        inventory = WindowInventory()
        chrome = {"sequence": 8, "pid": 123, "title": "Chrome",
                  "wm_class": "google-chrome.Google-chrome", "app_id": ""}
        with patch("jarvis_core.window_inventory.FileWindowManager._process_start_time",
                   return_value=None), patch.object(inventory, "_request") as request:
            self.assertFalse(inventory.close_window(chrome))
        request.assert_not_called()
        self.assertEqual(inventory.last_close_error, "browser_unverified")

    def test_reports_when_gnome_says_application_cannot_close(self):
        inventory = WindowInventory()
        window = {"sequence": 8, "pid": 123, "title": "App Center",
                  "wm_class": "snap-store", "app_id": "io.snapcraft.Store"}
        with patch.object(inventory, "list_windows", return_value=[window]), patch.object(
            inventory, "_request", return_value={"ok": False, "error": "window_cannot_close"}
        ):
            self.assertFalse(inventory.close_window(window))
        self.assertEqual(inventory.last_close_error, "app_refused")


class TabInventoryTests(unittest.TestCase):
    def test_exact_tab_identity_is_sent_to_same_bridge(self):
        with tempfile.TemporaryDirectory() as temporary:
            inventory = TabInventory(temporary)
            bridge = inventory.root / "bridge-test.sock"
            tab = {"bridge": str(bridge), "id": 2, "window_id": 3,
                   "title": "Example", "url": "https://example.com"}
            with patch.object(inventory, "_bridges", return_value=[bridge]), patch.object(
                inventory, "_request", side_effect=[
                    {"ok": True, "tabs": [{"id": 2, "window_id": 3,
                                           "title": "Updated", "url": "https://example.com"}]},
                    {"ok": True}, {"ok": True, "tabs": []},
                ]
            ) as request:
                self.assertTrue(inventory.close_tab(tab))
            self.assertEqual(request.call_args_list[1].args[1], {
                "action": "close", "tab": {"id": 2, "window_id": 3,
                                          "title": "Updated", "url": "https://example.com"}})

    def test_reports_partial_bridge_coverage(self):
        inventory = TabInventory("/tmp")
        with patch.object(inventory, "_bridges", return_value=[Path("/tmp/a"), Path("/tmp/b")]), patch.object(
            inventory, "_request", side_effect=[
                {"ok": True, "tabs": [{"id": 2, "window_id": 3,
                                       "title": "Example", "url": "https://example.com"}]},
                None,
            ]
        ):
            snapshot = inventory.snapshot()
        self.assertEqual((snapshot["detected"], snapshot["connected"]), (2, 1))
        self.assertEqual(len(snapshot["tabs"]), 1)

    def test_tab_close_stops_if_same_id_navigated_to_another_url(self):
        with tempfile.TemporaryDirectory() as temporary:
            inventory = TabInventory(temporary)
            bridge = inventory.root / "bridge-test.sock"
            tab = {"bridge": str(bridge), "id": 2, "window_id": 3,
                   "title": "Before", "url": "https://example.com/old"}
            with patch.object(inventory, "_bridges", return_value=[bridge]), patch.object(
                inventory, "_request", return_value={
                    "ok": True, "tabs": [{"id": 2, "window_id": 3,
                                          "title": "After", "url": "https://example.com/new"}],
                }
            ) as request:
                self.assertFalse(inventory.close_tab(tab))
            request.assert_called_once_with(bridge, {"action": "list"})

    def test_cdp_only_list_states_that_other_profiles_are_missing(self):
        with patch.object(jarvis.TAB_INVENTORY, "snapshot", return_value={
            "tabs": [], "detected": 0, "connected": 0,
        }), patch.object(jarvis, "_jarvis_chrome_ready", return_value=True), patch.object(
            jarvis, "_cdp_pages", return_value=[{
                "id": "target-1", "title": "YouTube", "url": "https://www.youtube.com/",
            }]
        ):
            self.assertTrue(jarvis.list_open_tabs())
        self.assertIn("YouTube", jarvis.last_command_response)
        self.assertIn("Chỉ thấy tab Chrome Jarvis", jarvis.last_command_response)

    def test_no_connected_browser_gives_setup_instruction(self):
        with patch.object(jarvis.TAB_INVENTORY, "snapshot", return_value={
            "tabs": [], "detected": 0, "connected": 0,
        }), patch.object(jarvis, "_jarvis_chrome_ready", return_value=False):
            self.assertTrue(jarvis.list_open_tabs())
        self.assertIn("chưa có Tab Bridge nào kết nối", jarvis.last_command_response)
        self.assertIn("chrome://extensions", jarvis.last_command_response)


class WindowCommandTests(unittest.IsolatedAsyncioTestCase):
    def test_parses_spoken_numbers_and_multiple_windows(self):
        self.assertEqual(jarvis.parse_listed_window_numbers("tắt cửa sổ 4, 5."), [4, 5])
        self.assertEqual(jarvis.parse_listed_window_numbers("đóng cửa sổ bốn và năm"), [4, 5])
        self.assertEqual(jarvis.parse_listed_window_numbers("tắt cửa sổ số 5"), [5])
        self.assertEqual(jarvis.parse_listed_window_numbers("tắt cửa sổ thứ 4 và cửa sổ 5"), [4, 5])

    async def test_routes_two_numbers_to_original_listed_identities(self):
        windows = [
            {"sequence": number, "pid": 100 + number, "title": f"App {number}",
             "wm_class": "test.App", "app_id": ""}
            for number in range(1, 6)
        ]
        with patch.object(jarvis, "last_window_results", windows), patch.object(
            jarvis.WINDOW_INVENTORY, "close_window", return_value=True
        ) as close:
            self.assertTrue(await jarvis.route_command(
                "tắt cửa sổ 4, 5.", allow_local_ai=False
            ))
        self.assertEqual([call.args[0] for call in close.call_args_list], windows[3:5])
        self.assertIn("4. ✅", jarvis.last_command_response)
        self.assertIn("5. ✅", jarvis.last_command_response)


if __name__ == "__main__":
    unittest.main()
