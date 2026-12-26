import unittest
from unittest.mock import patch
from jarvis_core import phone_presence
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from jarvis_core.phone_presence import PhonePresence


def event(content="away", number=10, age=0, hook=123, channel=456, edited=None):
    return SimpleNamespace(content=content, id=number, webhook_id=hook,
                           channel=SimpleNamespace(id=channel), edited_at=edited,
                           created_at=datetime.now(timezone.utc)-timedelta(seconds=age))


class TestPhonePresence(unittest.TestCase):
    def test_disabled(self):
        self.assertIsNone(PhonePresence(None, 456).accept(event()))
        self.assertIsNone(PhonePresence(123, None).accept(event()))

    def test_filter(self):
        for bad in [event(hook=99), event(channel=44), event(age=36), event(age=-5),
                    event(edited=True), event("tắt"), event("bật"), event("away now")]:
            self.assertIsNone(PhonePresence(123, 456).accept(bad))

    def test_transitions(self):
        gate = PhonePresence(123, 456)
        self.assertEqual(gate.accept(event()), "away")
        self.assertIsNone(gate.accept(event()))
        self.assertIsNone(gate.accept(event("away", 11)))
        self.assertEqual(gate.accept(event("home", 12)), "home")
        self.assertIsNone(gate.accept(event("away", 11)))
        self.assertEqual(gate.accept(event("away", 13)), "away")
        gate.last_seen -= 61
        self.assertEqual(gate.accept(event("away", 14)), "away")

    def test_first_away_after_resume_without_home(self):
        gate = PhonePresence(123, 456)
        with patch.object(phone_presence, "_last_resume", 0):
            self.assertEqual(gate.accept(event(number=10)), "away")
            # Model the delay between logind and Discord without sleeping.
            with patch.object(phone_presence.time, "time", return_value=event("away").created_at.timestamp() - 1):
                phone_presence.record_resume()
            self.assertIsNone(gate.accept(event(number=10)))
            self.assertIsNone(gate.accept(event(number=11, age=5)))
            self.assertEqual(gate.accept(event(number=12)), "away")
            self.assertIsNone(gate.accept(event(number=13)))
            # Model the delay between logind and Discord without sleeping.
            with patch.object(phone_presence.time, "time", return_value=event("away").created_at.timestamp() - 0.5):
                phone_presence.record_resume()
            self.assertEqual(gate.accept(event(number=14)), "away")
            self.assertIsNone(gate.accept(event(number=15)))

    def test_reconnect_after_resume_rejects_old_away(self):
        with patch.object(phone_presence, "_last_resume", 0):
            # Model the delay between logind and Discord without sleeping.
            with patch.object(phone_presence.time, "time", return_value=event("away").created_at.timestamp() - 1):
                phone_presence.record_resume()
            gate = PhonePresence(123, 456)
            self.assertIsNone(gate.accept(event(number=20, age=10)))
            self.assertEqual(gate.accept(event(number=21)), "away")
