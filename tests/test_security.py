import tempfile
import unittest
from pathlib import Path

from jarvis_core.security import (
    RemoteSecurity,
    classify_remote_command,
    redact_sensitive,
)


class SecurityPolicyTests(unittest.TestCase):
    def test_classifies_remote_risk(self):
        self.assertEqual(classify_remote_command("tình trạng hệ thống"), "normal")
        self.assertEqual(classify_remote_command("sleep sâu lúc 23:30"), "confirm")
        self.assertEqual(classify_remote_command("hủy sleep sâu"), "confirm")
        self.assertEqual(classify_remote_command("tắt PC"), "confirm")
        self.assertEqual(classify_remote_command("tắt thiết bị"), "confirm")
        self.assertEqual(
            classify_remote_command("gửi tin nhắn cho Minh với nội dung test"),
            "confirm",
        )
        self.assertEqual(
            classify_remote_command("sau 10s gửi tin nhắn cho Minh với nội dung test"),
            "normal",
        )
        self.assertEqual(classify_remote_command("đọc .env"), "forbidden")
        self.assertEqual(classify_remote_command("xóa vĩnh viễn file"), "forbidden")
        self.assertEqual(classify_remote_command("tóm tắt gmail"), "sensitive")
        self.assertEqual(classify_remote_command("gmail mới"), "sensitive")
        self.assertEqual(classify_remote_command("chụp màn hình"), "sensitive")
        self.assertEqual(classify_remote_command("bấm chuột tại 100 200"), "normal")
        self.assertEqual(classify_remote_command("nhấn nút Gửi"), "normal")
        self.assertEqual(classify_remote_command("di chuột đến 100 200"), "normal")
        self.assertEqual(classify_remote_command("cuộn xuống"), "normal")
        # A pointer-style phrase must not bypass confirmations for an
        # independently dangerous action.
        self.assertEqual(classify_remote_command("nhấn nút tắt PC"), "confirm")
        self.assertEqual(classify_remote_command("click xóa file"), "confirm")
        for command in (
            "đọc gmail", "gmail có gì", "tổng hợp gmail", "kiểm tra email",
            "tóm tắt mail", "tóm tắt thư điện tử",
            "help gmail", "help email", "help mail", "help thư điện tử",
            "trợ giúp gmail", "trợ giúp mail", "trợ giúp thư điện tử",
        ):
            self.assertEqual(classify_remote_command(command), "sensitive", command)

    def test_redacts_tokens_and_passwords(self):
        sample = "DISCORD_" + "TOKEN=" + "abc.def.123456789 " + "pass" + "word=hunter2"
        value = redact_sensitive(sample)
        self.assertNotIn("abc.def", value)
        self.assertNotIn("hunter2", value)

    def test_settings_rate_limit_and_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            security = RemoteSecurity(Path(directory))
            security.set_discord_enabled(False)
            self.assertFalse(security.settings()["discord_enabled"])
            self.assertTrue(security.is_allowed_when_locked("help bộ nhớ"))
            for _ in range(5):
                self.assertTrue(security.rate_limit(123))
            self.assertFalse(security.rate_limit(123))
            security.audit("discord", "sleep sâu", "confirm", "cancelled", 123, 456)
            self.assertEqual(security.recent_events(1)[0]["outcome"], "cancelled")


if __name__ == "__main__":
    unittest.main()

    def test_missing_corrupt_or_untyped_settings_are_locked(self):
        locked = {"discord_enabled": False, "dangerous_enabled": False}
        with tempfile.TemporaryDirectory() as directory:
            store = RemoteSecurity(directory)
            self.assertEqual(store.settings(), locked)
            for text in ("{", "null", "[]", "{}", '{"discord_enabled":true}',
                         '{"discord_enabled":"false","dangerous_enabled":true}'):
                store.settings_path.write_text(text)
                self.assertEqual(store.settings(), locked)
            store.set_discord_enabled(True)
            self.assertTrue(store.settings()["discord_enabled"])
            self.assertFalse(store.settings()["dangerous_enabled"])
            self.assertEqual(store.settings_path.stat().st_mode & 0o777, 0o600)
            store.settings_path.unlink()
            self.assertEqual(RemoteSecurity(directory).settings(), locked)


class DiscordGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_channel_does_not_start_bot(self):
        import jarvis
        from unittest.mock import patch
        with patch.dict(jarvis.os.environ, DISCORD_TOKEN="dummy", DISCORD_USER_ID="1",
                        DISCORD_CHANNEL_ID=""), patch.object(jarvis.discord, "Client") as client:
            self.assertFalse(await jarvis.start_discord_bot())
            client.assert_not_called()

    async def test_confirmation_checks_channel_and_current_policy(self):
        import jarvis
        from unittest.mock import AsyncMock, Mock, patch
        view = jarvis.DiscordDangerConfirmationView("test", 42, 22)
        event = Mock(channel_id=23, response=AsyncMock(), followup=AsyncMock())
        event.user.id = 42
        self.assertFalse(await view._check(event))
        event.channel_id = 22
        with patch.object(jarvis.CORE.security, "settings", return_value={
                "discord_enabled": False, "dangerous_enabled": True}), \
             patch.object(jarvis.CORE.security, "audit"), \
             patch.object(jarvis, "route_command", new=AsyncMock()) as route:
            await view.confirm.callback(event)
            route.assert_not_awaited()
            event.followup.send.assert_awaited_once()
