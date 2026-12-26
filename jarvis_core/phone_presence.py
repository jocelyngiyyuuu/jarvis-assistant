"""Accept only presence transitions from the dedicated Discord incoming webhook."""
import time


# Updated on the event loop by logind's resume listener. Discord can miss
# the home webhook while Ubuntu sleeps, or replay messages on reconnect.
_last_resume = 0.0


def record_resume():
    global _last_resume
    _last_resume = time.time()


class PhonePresence:
    def __init__(self, webhook_id, channel_id, *, events=("home", "away")):
        self.webhook_id = webhook_id
        self.channel_id = channel_id
        self.events = frozenset(events)
        self.last_id = 0
        self.state = None
        self.last_seen = 0
        self.resume_seen = _last_resume

    def accept(self, message):
        if (not self.webhook_id or not self.channel_id
                or message.webhook_id != self.webhook_id
                or message.channel.id != self.channel_id
                or message.edited_at is not None
                or message.content not in self.events
                or message.id <= self.last_id):
            return None
        created = message.created_at.timestamp()
        # Both GPS and bedtime can suspend the machine. Never act on a
        # delayed pre-resume webhook, even if Discord just reconnected.
        if created < _last_resume:
            return None
        if self.resume_seen != _last_resume:
            # New wake cycle, but keep last_id to reject replayed events.
            self.state = None
            self.resume_seen = _last_resume
        age = time.time() - created
        if not -2 <= age <= 30:
            return None
        self.last_id = message.id
        now = time.monotonic()
        if self.state == message.content and now - self.last_seen < 60:
            return None
        self.last_seen = now
        self.state = message.content
        return self.state
