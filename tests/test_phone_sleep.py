import unittest
from unittest.mock import patch
from jarvis_core import phone_presence
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from jarvis_core.phone_presence import PhonePresence

def event(content, number=10, age=0, hook=123, channel=456, edited=None):
    return SimpleNamespace(content=content, id=number, webhook_id=hook,
                           channel=SimpleNamespace(id=channel), edited_at=edited,
                           created_at=datetime.now(timezone.utc)-timedelta(seconds=age))


class SleepGuardTests(unittest.TestCase):
    def test_separate_webhook_action_preserves_presence(self):
        presence = PhonePresence(123, 456)
        sleep = PhonePresence(123, 456, events=("sleep",))
        self.assertIsNone(presence.accept(event("sleep")))
        self.assertEqual(presence.accept(event("away")), "away")
        self.assertEqual(presence.accept(event("home", 11)), "home")
        self.assertIsNone(sleep.accept(event("home")))
        self.assertIsNone(sleep.accept(event("sleep", hook=42)))
        self.assertIsNone(sleep.accept(event("sleep", channel=42)))
        self.assertIsNone(sleep.accept(event("sleep", age=40)))
        self.assertIsNone(sleep.accept(event("sleep", edited=True)))
        self.assertEqual(sleep.accept(event("sleep", 12)), "sleep")
        self.assertIsNone(sleep.accept(event("sleep", 12)))
        self.assertIsNone(sleep.accept(event("sleep", 13)))


    def test_sleep_does_not_replay_after_resume(self):
        with patch.object(phone_presence, "_last_resume", 0):
            gate = PhonePresence(123, 456, events=("sleep",))
            self.assertEqual(gate.accept(event("sleep", 10)), "sleep")
            # Model the delay between logind and Discord without sleeping.
            with patch.object(phone_presence.time, "time", return_value=event("away").created_at.timestamp() - 1):
                phone_presence.record_resume()
            for listener in (gate, PhonePresence(123, 456, events=("sleep",))):
                self.assertIsNone(listener.accept(event("sleep", 11, age=5)))
                self.assertEqual(listener.accept(event("sleep", 12)), "sleep")
                self.assertIsNone(listener.accept(event("sleep", 13)))
