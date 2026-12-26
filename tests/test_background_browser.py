import unittest
from unittest.mock import AsyncMock, Mock, patch
from pathlib import Path
import jarvis


class BackgroundBrowserTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(Path, 'mkdir'))
        self.enterContext(patch.object(Path, 'chmod'))
        self.enterContext(patch.object(jarvis.time, 'sleep'))
        self.enterContext(patch.object(jarvis.asyncio, 'sleep', new=AsyncMock()))
        self.enterContext(patch.object(jarvis, '_cdp_pages', return_value=[]))

    def test_headless_detection_accepts_chrome_rewritten_command_line(self):
        command = b'/opt/google/chrome/chrome --headless=new --other-flag'
        with patch.object(jarvis, '_jarvis_debug_port_owner_pid', return_value=123), \
             patch.object(jarvis, '_process_has_jarvis_chrome_args', return_value=True), \
             patch.object(Path, 'read_bytes', return_value=command):
            self.assertTrue(jarvis._jarvis_chrome_is_headless())

    def test_termination_validates_rewritten_command_line_without_real_signals(self):
        command = ('/opt/google/chrome/chrome '
                   f'--remote-debugging-port={jarvis.JARVIS_CHROME_DEBUG_PORT} '
                   f'--user-data-dir={jarvis.JARVIS_CHROME_DATA_DIR} --headless=new').encode()
        with patch.object(jarvis, '_jarvis_debug_port_owner_pid', return_value=123), \
             patch.object(Path, 'read_bytes', return_value=command), \
             patch.object(Path, 'exists', return_value=False), \
             patch.object(jarvis.os, 'kill') as signal:
            self.assertTrue(jarvis._terminate_jarvis_chrome())
        signal.assert_called_once_with(123, jarvis.signal.SIGTERM)

    def test_exited_child_is_reaped_before_switching_profile_mode(self):
        command = ('/opt/google/chrome/chrome '
                   f'--remote-debugging-port={jarvis.JARVIS_CHROME_DEBUG_PORT} '
                   f'--user-data-dir={jarvis.JARVIS_CHROME_DATA_DIR} --headless=new').encode()
        with patch.object(jarvis, '_jarvis_debug_port_owner_pid', return_value=123), \
             patch.object(Path, 'read_bytes', return_value=command), \
             patch.object(Path, 'exists', return_value=True), \
             patch.object(jarvis.os, 'kill'), \
             patch.object(jarvis.os, 'waitpid', return_value=(123, 0)) as reap:
            self.assertTrue(jarvis._terminate_jarvis_chrome())
        reap.assert_called_once_with(123, jarvis.os.WNOHANG)

    def test_background_launch_is_headless_and_silent(self):
        with patch.object(jarvis, '_jarvis_chrome_ready', side_effect=[False, True]), \
             patch.object(jarvis.subprocess, 'Popen') as launch:
            self.assertTrue(jarvis.ensure_jarvis_chrome('https://mail.google.com/', background=True))
        args = launch.call_args.args[0]
        self.assertIn('--headless=new', args)
        self.assertIn('--mute-audio', args)
        self.assertNotIn('--new-window', args)
        self.assertEqual(args[-1], 'https://mail.google.com/')

    def test_background_does_not_focus_or_add_tabs_in_visible_chrome(self):
        with patch.object(jarvis, '_jarvis_chrome_ready', return_value=True), \
             patch.object(jarvis, '_jarvis_chrome_is_headless', return_value=False), \
             patch.object(jarvis, '_ensure_jarvis_chrome_tab') as tab, \
             patch.object(jarvis.subprocess, 'Popen') as launch:
            self.assertTrue(jarvis.ensure_jarvis_chrome('https://mail.google.com/', background=True))
        tab.assert_not_called()
        launch.assert_not_called()

    def test_background_can_prepare_gmail_tab_inside_headless_chrome(self):
        with patch.object(jarvis, '_jarvis_chrome_ready', return_value=True), \
             patch.object(jarvis, '_jarvis_chrome_is_headless', return_value=True), \
             patch.object(jarvis, '_ensure_jarvis_chrome_tab', return_value=True) as tab:
            self.assertTrue(jarvis.ensure_jarvis_chrome('https://mail.google.com/', background=True))
        tab.assert_called_once_with('https://mail.google.com/')

    def test_redirected_gmail_tab_is_reused_without_creating_duplicates(self):
        with patch.object(jarvis, '_jarvis_chrome_ready', return_value=True), \
             patch.object(jarvis, '_jarvis_chrome_is_headless', return_value=True), \
             patch.object(jarvis, '_cdp_pages', return_value=[{
                 'id':'hidden-gmail', 'type':'page', 'url':'https://mail.google.com/mail/u/1/#inbox'
             }]), patch.object(jarvis, '_ensure_jarvis_chrome_tab') as tab:
            self.assertTrue(jarvis.ensure_jarvis_chrome(
                'https://mail.google.com/mail/u/?authuser=user%40example.com', background=True))
        tab.assert_not_called()

    def test_explicit_open_switches_hidden_browser_to_visible(self):
        with patch.object(jarvis, '_jarvis_chrome_ready', side_effect=[True, False, True]), \
             patch.object(jarvis, '_jarvis_chrome_is_headless', return_value=True), \
             patch.object(jarvis, '_terminate_jarvis_chrome', return_value=True) as stop, \
             patch.object(jarvis.subprocess, 'Popen') as launch:
            self.assertTrue(jarvis.ensure_jarvis_chrome('https://www.youtube.com/'))
        stop.assert_called_once()
        args = launch.call_args.args[0]
        self.assertIn('--new-window', args)
        self.assertNotIn('--headless=new', args)

    def test_failed_hidden_shutdown_does_not_start_a_second_profile_owner(self):
        with patch.object(jarvis, '_jarvis_chrome_ready', return_value=True), \
             patch.object(jarvis, '_jarvis_chrome_is_headless', return_value=True), \
             patch.object(jarvis, '_terminate_jarvis_chrome', return_value=False), \
             patch.object(jarvis.subprocess, 'Popen') as launch:
            self.assertFalse(jarvis.ensure_jarvis_chrome())
        launch.assert_not_called()

    async def test_poll_requests_hidden_browser_without_bringing_it_forward(self):
        with patch.object(jarvis, 'read_gmail_inbox', new=AsyncMock(return_value={
            'ok':False, 'reason':'not_open', 'messages':[]
        })) as read:
            result = await jarvis.check_gmail_for_notifications()
        read.assert_awaited_once_with(limit=30, unread_only=True, bring_to_front=False, background=True)
        self.assertEqual(result['status'], 'not_open')

    async def test_background_read_passes_gmail_url_to_connector(self):
        with patch.object(jarvis, 'get_mcp_session', new=AsyncMock(return_value=Mock())) as connect, \
             patch.object(jarvis, 'configured_gmail_url', return_value='https://mail.google.com/'), \
             patch.object(jarvis, 'find_gmail_page', new=AsyncMock(return_value=None)):
            await jarvis.read_gmail_inbox(background=True)
        connect.assert_awaited_once_with(background_url='https://mail.google.com/')
