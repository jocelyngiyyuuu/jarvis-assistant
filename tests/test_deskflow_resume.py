import unittest
from unittest.mock import AsyncMock, patch

from jarvis_core import deskflow_resume as df


class DeskflowTests(unittest.IsolatedAsyncioTestCase):
    def test_instance(self):
        with patch.object(df.subprocess, "check_output", return_value="another 12\n" + df.APP + "\t234\n"):
            self.assertEqual(df.instance(), "234")

    async def test_wait_for_unlock(self):
        with patch.object(df, "instance", return_value="23"), \
             patch.object(df, "screen_locked", side_effect=[True, True, False]), \
             patch.object(df.asyncio, "sleep", AsyncMock()) as delay, \
             patch.object(df, "reconnect") as restart:
            await df.refresh_deskflow()
            self.assertEqual(delay.await_count, 3)
            restart.assert_called_once_with("23")

    async def test_disabled(self):
        with patch.object(df, "instance", return_value=None), patch.object(df, "reconnect") as restart:
            await df.refresh_deskflow()
            restart.assert_not_called()

    def test_skip_if_changed_or_locked(self):
        with patch.object(df, "instance", side_effect=[None, "22", "23"]), \
             patch.object(df, "screen_locked", return_value=True), \
             patch.object(df.subprocess, "run") as run:
            for _ in range(3):
                df.reconnect("23")
            run.assert_not_called()

    def test_reconnect_one_instance(self):
        with patch.object(df, "instance", side_effect=["23", None]), \
             patch.object(df, "screen_locked", return_value=False), \
             patch.object(df.subprocess, "run") as run:
            df.reconnect("23")
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args_list[0].args[0], [df.FLATPAK, "kill", "23"])
            self.assertIn("--user", run.call_args.args[0])
