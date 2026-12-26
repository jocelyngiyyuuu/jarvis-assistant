import unittest
from unittest.mock import Mock, patch

import jarvis


class WakeOnLanTests(unittest.IsolatedAsyncioTestCase):
    def test_magic_packet_has_standard_layout(self):
        packet = jarvis.build_wol_magic_packet("34:5A:60:F4:61:90")
        self.assertEqual(len(packet), 102)
        self.assertEqual(packet[:6], b"\xff" * 6)
        self.assertEqual(packet[6:12], bytes.fromhex("345A60F46190"))
        self.assertEqual(packet[-6:], bytes.fromhex("345A60F46190"))

    def test_invalid_mac_is_rejected(self):
        with self.assertRaises(ValueError):
            jarvis.build_wol_magic_packet("not-a-mac")

    def test_sender_broadcasts_three_packets(self):
        client = Mock()
        context = Mock()
        context.__enter__ = Mock(return_value=client)
        context.__exit__ = Mock(return_value=False)
        with patch.object(jarvis.socket, "socket", return_value=context):
            count = jarvis.send_wake_on_lan(
                "34:5A:60:F4:61:90",
                broadcast="192.168.2.255",
                port=9,
            )
        self.assertEqual(count, 3)
        client.setsockopt.assert_called_once_with(
            jarvis.socket.SOL_SOCKET, jarvis.socket.SO_BROADCAST, 1
        )
        self.assertEqual(client.sendto.call_count, 3)
        self.assertEqual(
            client.sendto.call_args.args[1], ("192.168.2.255", 9)
        )

    def test_reliable_sender_spreads_multiple_wol_bursts(self):
        with patch.object(
            jarvis, "send_wake_on_lan", return_value=3
        ) as send, patch.object(jarvis.time, "sleep") as sleep:
            count = jarvis.send_reliable_wake_on_lan(bursts=5, interval=1.0)
        self.assertEqual(count, 15)
        self.assertEqual(send.call_count, 5)
        self.assertEqual(sleep.call_count, 4)

    async def test_bat_pc_routes_to_wol_sender(self):
        for command in ("bật PC", "bật máy tính", "đánh thức PC"):
            with self.subTest(command=command), patch.object(
                jarvis, "send_wake_on_lan", return_value=3
            ) as send:
                handled = await jarvis.route_command(
                    command, allow_local_ai=False
                )
                self.assertTrue(handled)
                send.assert_called_once_with()
                self.assertIn("Đã bật PC", jarvis.last_command_response)

    def test_shutdown_pc_uses_non_interactive_ssh(self):
        result = Mock(returncode=0)
        with patch.object(jarvis.subprocess, "run", return_value=result) as run:
            self.assertTrue(jarvis.shutdown_remote_pc("USER", "192.168.2.13"))
        run.assert_called_once_with(
            [
                "ssh",
                "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=10",
                "-o", "ConnectionAttempts=1",
                "USER@192.168.2.13",
                "shutdown /s /t 0",
            ],
            stdout=jarvis.subprocess.DEVNULL,
            stderr=jarvis.subprocess.PIPE,
            text=True,
            timeout=15,
            check=False,
        )

    def test_shutdown_wakes_unreachable_pc_once_then_retries(self):
        self.enterContext(patch.object(jarvis, "WOL_PC_MAC", "02:00:00:00:00:01"))
        timeout = Mock(
            returncode=255,
            stderr="ssh: connect to host example port 22: Connection timed out",
        )
        success = Mock(returncode=0, stderr="")
        with patch.object(
            jarvis.subprocess, "run", side_effect=[timeout, success]
        ) as run, patch.object(
            jarvis, "send_reliable_wake_on_lan", return_value=15
        ) as wake, patch.object(jarvis.time, "sleep") as sleep:
            self.assertTrue(
                jarvis.shutdown_remote_pc(
                    "USER", "pc.example", attempts=2, retry_delay=0
                )
            )
        self.assertEqual(run.call_count, 2)
        wake.assert_called_once_with()
        sleep.assert_called_once_with(0.0)

    def test_shutdown_does_not_wake_pc_for_authentication_failure(self):
        denied = Mock(
            returncode=255,
            stderr="user@pc: Permission denied (publickey,password,keyboard-interactive).",
        )
        with patch.object(
            jarvis.subprocess, "run", return_value=denied
        ), patch.object(jarvis, "send_reliable_wake_on_lan") as wake, patch.object(
            jarvis.time, "sleep"
        ):
            with self.assertRaisesRegex(OSError, "xác thực SSH"):
                jarvis.shutdown_remote_pc(
                    "USER", "pc.example", attempts=2, retry_delay=0
                )
        wake.assert_not_called()

    def test_shutdown_reports_unreachable_pc_without_leaking_target(self):
        timeout = Mock(
            returncode=255,
            stderr="ssh: connect to host secret.example port 22: Connection timed out",
        )
        with patch.object(
            jarvis.subprocess, "run", return_value=timeout
        ), patch.object(
            jarvis, "send_reliable_wake_on_lan", side_effect=OSError("broadcast unavailable")
        ), patch.object(jarvis.time, "sleep"):
            with self.assertRaises(OSError) as caught:
                jarvis.shutdown_remote_pc(
                    "USER", "secret.example", attempts=1, retry_delay=0
                )
        detail = str(caught.exception)
        self.assertIn("không kết nối được", detail)
        self.assertNotIn("secret.example", detail)

    async def test_tat_pc_routes_to_ssh_shutdown(self):
        with patch.object(jarvis, "shutdown_remote_pc", return_value=True) as shutdown:
            handled = await jarvis.route_command(
                "tắt PC", allow_local_ai=False
            )
        self.assertTrue(handled)
        shutdown.assert_called_once_with()
        self.assertIn("Đã tắt PC", jarvis.last_command_response)

    async def test_double_clap_wakes_pc_without_voice_capture(self):
        async def inline_thread(function, *args):
            return function(*args)

        with patch.object(jarvis, "CLAP_PC_CONTROL_ENABLED", True), \
             patch.object(jarvis.asyncio, "to_thread", side_effect=inline_thread), \
             patch.object(
                 jarvis, "send_reliable_wake_on_lan", return_value=15
             ) as wake:
            self.assertTrue(await jarvis.handle_device_clap_trigger("double_clap"))
        wake.assert_called_once_with()

    async def test_single_clap_shuts_down_pc_without_voice_capture(self):
        async def inline_thread(function, *args):
            return function(*args)

        with patch.object(jarvis, "CLAP_PC_CONTROL_ENABLED", True), \
             patch.object(jarvis.asyncio, "to_thread", side_effect=inline_thread), \
             patch.object(jarvis, "shutdown_remote_pc", return_value=True) as shutdown:
            self.assertTrue(await jarvis.handle_device_clap_trigger("single_clap"))
        shutdown.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
