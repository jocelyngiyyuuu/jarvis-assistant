"""Persistent, Discord-only daily Gmail digests at 22:00 Vietnam time."""

import asyncio
from contextlib import closing
from datetime import datetime, timedelta, time
import hashlib
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo


TZ = ZoneInfo("Asia/Ho_Chi_Minh")
SEND_TIME = time(22, 0)


def local_now(now=None):
    value = now or datetime.now(TZ)
    if value.tzinfo is None:
        raise ValueError("Digest time must include a timezone")
    return value.astimezone(TZ)


def window_for(day):
    end = datetime.combine(day, SEND_TIME, TZ)
    return end - timedelta(days=1), end


def split_messages(text, limit=1850):
    chunks = []
    while len(text) > limit:
        at = text.rfind("\n", 0, limit)
        if at < limit // 3:
            at = limit
        chunks.append(text[:at].rstrip())
        text = text[at:].lstrip()
    if text:
        chunks.append(text)
    return chunks


class GmailDigestStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS config (
                    id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL,
                    start_day TEXT NOT NULL);
                INSERT OR IGNORE INTO config VALUES (1, 0, '9999-12-31');
                CREATE TABLE IF NOT EXISTS deliveries (
                    account TEXT NOT NULL, day TEXT NOT NULL, chunks TEXT NOT NULL,
                    next_chunk INTEGER NOT NULL DEFAULT 0, channel_id TEXT,
                    delivered_at TEXT, PRIMARY KEY(account, day));
            """)
            db.commit()
        self.path.chmod(0o600)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def settings(self):
        with closing(self.connect()) as db:
            return dict(db.execute("SELECT * FROM config WHERE id=1").fetchone())

    def enable(self, now=None):
        now = local_now(now)
        first = now.date() if now.time() < SEND_TIME else now.date() + timedelta(days=1)
        with closing(self.connect()) as db:
            db.execute("UPDATE config SET enabled=1,start_day=? WHERE id=1 AND enabled=0", (first.isoformat(),))
            db.commit()

    def disable(self):
        with closing(self.connect()) as db:
            db.execute("UPDATE config SET enabled=0 WHERE id=1")
            db.commit()

    def due_day(self, now=None):
        now = local_now(now)
        config = self.settings()
        if not config["enabled"]:
            return None
        day = now.date() if now.time() >= SEND_TIME else now.date() - timedelta(days=1)
        return day if day.isoformat() >= config["start_day"] else None

    def delivery(self, account, day):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM deliveries WHERE account=? AND day=?",
                             (account, day.isoformat())).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["chunks"] = json.loads(result["chunks"])
        return result

    def prepare(self, account, day, chunks):
        with closing(self.connect()) as db:
            db.execute("INSERT OR IGNORE INTO deliveries(account,day,chunks) VALUES(?,?,?)",
                       (account, day.isoformat(), json.dumps(chunks, ensure_ascii=False)))
            db.commit()

    def advance(self, account, day, next_chunk, channel_id, now=None):
        with closing(self.connect()) as db:
            db.execute("UPDATE deliveries SET next_chunk=?,channel_id=? WHERE account=? AND day=?",
                       (next_chunk, str(channel_id), account, day.isoformat()))
            db.commit()

    def finish(self, account, day, now=None):
        with closing(self.connect()) as db:
            db.execute("UPDATE deliveries SET delivered_at=? WHERE account=? AND day=?",
                       (local_now(now).isoformat(), account, day.isoformat()))
            db.commit()


async def build_digest(host, day, result):
    start, end = window_for(day)
    messages = result["messages"]
    lines = [f"📧 **TỔNG KẾT GMAIL — {day:%d/%m/%Y}**",
             f"{start:%H:%M %d/%m} → {end:%H:%M %d/%m} (giờ Việt Nam)",
             f"Đã đọc và chưa đọc · {len(messages)} luồng thư nhận được."]
    if result.get("truncated"):
        lines.append("⚠️ Đạt giới hạn quét; bản này chưa bao gồm toàn bộ kết quả.")
    if not messages:
        lines.append("Không có thư nhận được trong khoảng thời gian này.")
    for offset in range(0, len(messages), 10):
        batch = messages[offset:offset + 10]
        try:
            summary = await asyncio.to_thread(host.CORE.local_ai.summarize_gmail, batch,
                                              folder="kết quả tìm kiếm 24 giờ")
        except RuntimeError:
            summary = host.format_gmail_preview_summary(batch, limit=10)
        if len(messages) > 10:
            lines.append(f"\n**Nhóm thư {offset + 1}–{offset + len(batch)}**")
        lines.append(summary)
    lines.append("\nDựa trên tiêu đề và đoạn xem trước; không đánh dấu thư đã đọc. Không gồm Spam, Thùng rác và thư do bạn gửi.")
    return host.redact_sensitive("\n\n".join(lines))


async def send_due_digest(host, *, now=None):
    """Send only the latest due window; never call speech or add a spoken reply."""
    store = host.CORE.gmail_digest
    day = store.due_day(now)
    if day is None:
        return {"status": "not_due"}
    account = host.configured_gmail_account()
    if not account:
        return {"status": "no_account"}
    key = hashlib.sha256(account.encode()).hexdigest()
    delivery = store.delivery(key, day)
    if delivery and delivery["delivered_at"]:
        return {"status": "already_sent"}
    channel = await host.get_discord_notification_channel()
    if channel is None:
        return {"status": "no_channel"}
    if delivery and delivery["channel_id"] and str(channel.id) != delivery["channel_id"]:
        return {"status": "channel_changed"}
    if delivery is None:
        from .gmail_digest_reader import read_day
        async with host.discord_command_lock:
            result = await read_day(host, *window_for(day))
        if not result["ok"]:
            return {"status": result["reason"]}
        text = await build_digest(host, day, result)
        store.prepare(key, day, split_messages(text))
        delivery = store.delivery(key, day)
    for index in range(delivery["next_chunk"], len(delivery["chunks"])):
        if not store.settings()["enabled"]:
            return {"status": "disabled"}
        # Discord's default no-mentions policy is retained. An email cannot ping
        # users or roles through text in its subject/preview.
        await channel.send(delivery["chunks"][index])
        store.advance(key, day, index + 1, channel.id, now)
    store.finish(key, day, now)
    return {"status": "sent", "day": day.isoformat()}


async def digest_loop(host):
    while True:
        try:
            result = await send_due_digest(host)
            if result["status"] == "sent":
                print(f"Jarvis: Đã gửi tổng kết Gmail ngày {result['day']} qua Discord (không đọc).")
        except asyncio.CancelledError:
            raise
        except Exception:
            # Do not print private subjects or model output on failures.
            print("Jarvis: Chưa gửi được tổng kết Gmail; sẽ thử lại.")
        await asyncio.sleep(60)


def handle_digest_command(host, command):
    from .text import normalize_text

    plain = normalize_text(command)
    if plain in {"bat tong ket gmail hang ngay", "bat tong ket gmail 22h"}:
        host.CORE.gmail_digest.enable()
        message = "✅ Đã bật tổng kết Gmail lúc 22:00 hằng ngày (giờ Việt Nam), chỉ gửi Discord, không đọc."
    elif plain in {"tat tong ket gmail hang ngay", "huy lich tong ket gmail"}:
        host.CORE.gmail_digest.disable()
        message = "✅ Đã tắt lịch tổng kết Gmail hằng ngày."
    elif plain in {"lich tong ket gmail", "trang thai tong ket gmail"}:
        settings = host.CORE.gmail_digest.settings()
        if settings["enabled"]:
            message = ("📧 Tổng kết Gmail: đang bật, lúc 22:00 hằng ngày (Asia/Ho_Chi_Minh). "
                       "Thư nhận được trong 24 giờ, chỉ gửi Discord, không đọc thành tiếng. "
                       f"Bắt đầu từ {settings['start_day']}.")
        else:
            message = "📧 Lịch tổng kết Gmail hằng ngày đang tắt."
    else:
        return False
    host.set_command_response(message, spoken_message=False)
    return True
