"""One-shot ESP32 wake notifications and the Ubuntu alarm player."""
import asyncio
import json
import os
from pathlib import Path
import re
import subprocess
import time

VIDEO = "https://www.youtube.com/watch?v=iGJuDHh3blQ&autoplay=1"
BELL = "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"
MARKER = re.compile(r"⏰ Báo thức Ubuntu · <t:(\d{10}):T>")
STATE = Path.home() / ".local/state/jarvis/alarm-last"
STOP = {"tắt báo thức", "tat bao thuc", "dừng báo thức", "dung bao thuc"}
SCHEDULE = re.compile(r"⏰ ESP32 sẽ mở máy <t:(\d{10}):F>(.*)")
SKIP = STATE.with_name("alarm-skip")
PLAYER = """async () => {
  const v = document.querySelector('#movie_player video');
  if (!v) return null;
  const p = document.querySelector('#movie_player');
  if (!p.classList.contains('ad-showing')) v.loop = true;
  if (!v.dataset.jarvisAlarm) {
    p.unMute?.(); p.setVolume?.(100);
    v.volume = 1; v.muted = false;
    v.dataset.jarvisAlarm = '1';
  }
  if (v.paused || v.ended) await v.play();
  if (v.muted || v.volume === 0 || v.paused || !v.webkitAudioDecodedByteCount) return null;
  return v.currentTime;
}"""


_DEVICE = r"(?:quạt|quat|máy lạnh|may lanh)"
_TARGETS = rf"{_DEVICE}(?: *(?:và |va |/) *{_DEVICE})?"
_DEVICE_CLOCK = re.compile(
    rf"(?:(?:bật|bat|mở|mo|tắt|tat) +{_TARGETS} *(?:sau|lúc|luc).*|"
    rf"(?:hủy lịch|huỷ lịch|huy lich|lịch|lich) +(?:(?:bật|bat|mở|mo|tắt|tat) +)?{_TARGETS})"
)


_AC_TEMPERATURE = re.compile(
    r"(?:(?:(?:bật )?máy lạnh|(?:bat )?may lanh|tăng|tang|giảm|giam) [0-9]+ *(?:độ|do|°c)"
    r"|(?:máy lạnh bao nhiêu độ|may lanh bao nhieu do)\??)"
)


def esp_command(text):
    text = text.strip().casefold()
    if _DEVICE_CLOCK.fullmatch(text):
        fan = "quạt" in text or "quat" in text
        ac = "máy lạnh" in text or "may lanh" in text
        return ((not fan or os.getenv("ESP32_DISCORD_FAN_ENABLED") == "1")
                and (not ac or os.getenv("ESP32_DISCORD_AC_ENABLED") == "1"))
    if _AC_TEMPERATURE.fullmatch(text):
        return os.getenv("ESP32_DISCORD_AC_ENABLED") == "1"
    if text in {"bật máy lạnh", "tắt máy lạnh", "bat may lanh", "tat may lanh",
                "bật turbo", "bat turbo", "tắt turbo", "tat turbo",
                "bật máy lạnh turbo", "bat may lanh turbo"}:
        return os.getenv("ESP32_DISCORD_AC_ENABLED") == "1"
    if text in {"bật quạt", "mở quạt", "tắt quạt", "bat quat", "mo quat", "tat quat",
                "quay quạt", "quay quat"}:
        return os.getenv("ESP32_DISCORD_FAN_ENABLED") == "1"
    return text in {"bật", "lịch bật", "lịch mở máy", "hủy lịch bật", "huỷ lịch bật",
                    "hủy lịch mở máy"} or text.startswith(("mở máy lúc", "bật lúc", "bật máy lúc"))


def pactl(*args):
    return subprocess.check_output(["pactl", *args], text=True, timeout=3,
                                   env={**os.environ, "LC_ALL": "C"}).strip()


def volume_snapshot():
    sink = pactl("get-default-sink")
    details = json.loads(pactl("-f", "json", "list", "sinks"))
    device = next(d for d in details if d["name"] == sink)
    return sink, [str(v["value"]) for v in device["volume"].values()], device["mute"]


async def fallback(page=None):
    while page is None or not page.is_closed():
        proc = await asyncio.create_subprocess_exec("paplay", BELL)
        try:
            await proc.wait()
        finally:
            if proc.returncode is None:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
                await proc.wait()
        await asyncio.sleep(0.6)


def screen_locked():
    # If Shell is still recovering, don't depend on its display server.
    try:
        state = subprocess.check_output(
            ["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
             "--object-path", "/org/gnome/ScreenSaver", "--method",
             "org.gnome.ScreenSaver.GetActive"], timeout=1, text=True,
            stderr=subprocess.DEVNULL)
        return state.strip() != "(false,)"
    except (OSError, subprocess.SubprocessError):
        return True


async def cancel_bell(bell):
    if bell:
        bell.cancel()
        await asyncio.gather(bell, return_exceptions=True)


async def play_window(pw, locked):
    from playwright.async_api import Error
    bell = asyncio.create_task(fallback())
    browser = None
    page = None
    try:
        browser = await pw.chromium.launch(
            channel="chrome", chromium_sandbox=True, headless=locked,
            ignore_default_args=["--mute-audio"],
            args=["--autoplay-policy=no-user-gesture-required", "--disable-gpu",
                  "--ozone-platform=" + ("headless" if locked else "wayland")])
        page = await browser.new_page()
        await page.goto(VIDEO, wait_until="domcontentloaded", timeout=15000)
        previous = None
        changed = time.monotonic()
        while not page.is_closed():
            position = await asyncio.wait_for(page.evaluate(PLAYER), 5)
            if position is not None and position != previous:
                if previous is not None and bell:
                    await cancel_bell(bell)
                    bell = None
                    print("Jarvis: alarm audio decoding, locked =", locked, flush=True)
                previous = position
                changed = time.monotonic()
            if time.monotonic() - changed > 12:
                raise asyncio.TimeoutError("Video stalled")
            await asyncio.sleep(1)
        if locked:
            raise RuntimeError("Background alarm stopped")
    except (Error, asyncio.TimeoutError) as error:
        if not locked and page and page.is_closed():
            return False
        print("Jarvis: local alarm", type(error).__name__, flush=True)
        if not bell:
            bell = asyncio.create_task(fallback())
        if locked:
            if browser and browser.is_connected():
                await browser.close()
            await bell
            return
        if page:
            await page.goto("about:blank")
            await page.set_content("<h1>Báo thức dự phòng</h1>Đóng cửa sổ này để tắt chuông.")
            while not page.is_closed():
                await asyncio.sleep(0.3)
        else:
            await bell
    finally:
        await cancel_bell(bell)
        if browser and browser.is_connected():
            await browser.close()
    return False


async def youtube():
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        locked = await asyncio.to_thread(screen_locked)
        await play_window(pw, locked)


async def play():
    snapshot = None
    try:
        for _ in range(8):
            try:
                snapshot = volume_snapshot()
                if snapshot[0] != "auto_null":
                    break
            except Exception:
                pass
            await asyncio.sleep(1)
        if snapshot:
            pactl("set-sink-volume", snapshot[0], "100%")
            pactl("set-sink-mute", snapshot[0], "0")
        await youtube()
    except Exception as exc:
        print("Jarvis: alarm fallback", type(exc).__name__, flush=True)
        await fallback()
    finally:
        if snapshot:
            sink, levels, muted = snapshot
            try:
                pactl("set-sink-mute", sink, str(int(muted)))
                pactl("set-sink-volume", sink, *levels)
            except (OSError, subprocess.SubprocessError):
                print("Jarvis: could not restore alarm volume", flush=True)


class WakeAlarm:
    def __init__(self):
        self.task = None
        self.last_unlock = 0
        self._recover_lock = asyncio.Lock()

    async def handle_unlock(self):
        self.last_unlock = time.time()
        if await self.stop():
            print("Jarvis: alarm stopped on Ubuntu unlock.", flush=True)

    async def watch_unlock(self):
        # Listen even before the ESP32 message arrives. Discord can reconnect
        # after the user has already dismissed the lock screen.
        while True:
            process = None
            try:
                process = await asyncio.create_subprocess_exec(
                    "/usr/bin/gdbus", "monitor", "--session", "--dest",
                    "org.gnome.ScreenSaver", "--object-path", "/org/gnome/ScreenSaver",
                    stdout=asyncio.subprocess.PIPE)
                async for line in process.stdout:
                    if line.strip().endswith(b"org.gnome.ScreenSaver.ActiveChanged (false,)"):
                        await self.handle_unlock()
            except OSError as exc:
                print("Jarvis: unlock monitor", type(exc).__name__, flush=True)
            finally:
                if process and process.returncode is None:
                    try:
                        process.terminate()
                    except ProcessLookupError:
                        pass
                    await process.wait()
            await asyncio.sleep(3)

    def accept(self, message, bot_id, channel_id):
        if (not bot_id or not channel_id or message.author.id != bot_id
                or message.channel.id != channel_id or message.webhook_id or message.edited_at):
            return
        match = MARKER.fullmatch(message.content)
        if not match:
            return
        due = int(match[1])
        if not 0 <= time.time() - due <= 180:
            return
        STATE.parent.mkdir(exist_ok=True, parents=True)
        if STATE.exists() and STATE.read_text().strip() == str(due):
            return
        STATE.write_text(str(due))
        if SKIP.exists() and SKIP.read_text().strip() == str(due):
            print("Jarvis: skipped cancelled alarm.", flush=True)
            return
        if due <= self.last_unlock:
            print("Jarvis: ignored alarm delivered after unlock.", flush=True)
            return
        if not self.task or self.task.done():
            self.task = asyncio.create_task(play())

    async def recover(self, channel, bot_id, owner_id, channel_id):
        if not channel or channel.id != channel_id:
            return
        # Ready, resumed and logind may fire together before DNS is back.
        if self._recover_lock.locked():
            return
        async with self._recover_lock:
            for delay in (0, 2, 5, 10, 20):
                if delay:
                    await asyncio.sleep(delay)
                try:
                    await asyncio.wait_for(
                        self._read_history(channel, bot_id, owner_id, channel_id), 12
                    )
                    return
                except Exception as error:
                    print("Jarvis: alarm history", type(error).__name__, flush=True)
                    if getattr(error, "status", None) in (401, 403, 404):
                        return

    async def _read_history(self, channel, bot_id, owner_id, channel_id):
        async for msg in channel.history(limit=30):
            if msg.created_at.timestamp() < time.time() - 185:
                break
            if msg.author.id == owner_id and msg.content.strip().casefold() in STOP:
                break
            if msg.author.id == bot_id and MARKER.fullmatch(msg.content):
                self.accept(msg, bot_id, channel_id)
                break

    async def skip_scheduled(self, channel, bot_id, channel_id):
        """Silence only the latest confirmed alarm. Leave ESP32 wake intact."""
        if not channel or not bot_id or not channel_id or channel.id != channel_id:
            return None
        async for msg in channel.history(limit=100):
            if msg.author.id != bot_id or msg.webhook_id or msg.edited_at:
                continue
            text = msg.content.strip()
            if text in {"Đã hủy lịch bật máy.", "Chưa có lịch bật máy."}:
                return None
            match = SCHEDULE.fullmatch(text)
            if not match:
                continue
            due = int(match[1])
            if not match[2].startswith(" và bật báo thức") or not -180 <= due - time.time() <= 86400:
                return None
            SKIP.parent.mkdir(exist_ok=True, parents=True)
            SKIP.write_text(str(due))
            await self.stop()
            return time.strftime("%H:%M", time.localtime(due))
        return None

    async def stop(self):
        if self.task and not self.task.done():
            task = self.task
            if not task.cancelling():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return True
        return False
