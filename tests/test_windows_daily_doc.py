import unittest
from unittest.mock import patch

import jarvis
from jarvis_core import windows_daily_doc as doc
from jarvis_core.help_catalog import HELP_CATEGORIES


class DailyDocTests(unittest.IsolatedAsyncioTestCase):
    async def test_jarvis_and_gui(self):
        commands = dict((v, doc.parse_command(v)) for _, v in HELP_CATEGORIES['power']['commands']
                        if doc.parse_command(v))
        self.assertEqual(set(commands.values()), {'open', 'enable', 'disable', 'status'})
        with patch.object(doc, 'control', return_value='OK') as control:
            for command, action in commands.items():
                self.assertTrue(await jarvis.route_command(command, source='discord', allow_local_ai=False))
                control.assert_called_with(action, jarvis.PC_SSH_USER, jarvis.PC_SSH_HOST)
                self.assertEqual(jarvis.last_command_response, 'OK')

    def test_fixed_actions(self):
        self.assertEqual(doc.parse_command('Mở tài liệu PC'), 'open')
        self.assertIsNone(doc.parse_command('tắt PC'))
        self.assertIsNone(doc.parse_command('mở tài liệu PC https://example.com'))
        with patch.object(doc, 'remote', return_value=['enabled', '2026-12-22']):
            self.assertIn('2026-12-22', doc.control('status', 'user', 'pc'))

    def test_extra_page_is_automatic_only(self):
        url = "https://docs.google.com/document/d/example/edit"
        dots = "https://chatgpt.com/dots/" + "a"*64 + "~" + "b"*32
        with patch.dict(doc.os.environ, JARVIS_DAILY_DOC_URL=url, JARVIS_DAILY_DOTS_URL=dots):
            script = doc.installation_script()
            self.assertIn("if($auto){Start-Process -FilePath '" + dots + "'}", script)
            self.assertLess(script.index(url), script.index(dots))
            self.assertLess(script.index(dots), script.index("WriteAllText"))
            doc.os.environ["JARVIS_DAILY_DOTS_URL"] += "';exit"
            with self.assertRaises(ValueError):
                doc.installation_script()
