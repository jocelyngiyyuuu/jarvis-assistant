"""React to logind resume events independently of Discord reconnects."""

import asyncio

from .deskflow_resume import refresh_deskflow
from .phone_presence import record_resume


async def wake_windows(send_wol):
    # LAN can take several seconds to reconnect. UDP success alone doesn't
    # mean the packet reached the PC, so spread the sends across link recovery.
    sent = 0
    bursts = 0
    for delay in (0, 2, 2, 2, 3, 3, 4, 5, 6, 8):
        await asyncio.sleep(delay)
        try:
            sent += await asyncio.to_thread(send_wol)
            bursts += 1
            if bursts >= 5:
                break
        except OSError:
            continue
        except ValueError:
            break
    print(f"Jarvis: resume sent {sent} Windows WOL packets.", flush=True)


async def notify_resume(get_channel):
    # The gateway can still look ready briefly after a long sleep.
    for delay in (0, 2, 4, 8, 15, 30, 60):
        await asyncio.sleep(delay)
        try:
            channel = await asyncio.wait_for(get_channel(), 10)
            if channel is None:
                continue
            await channel.send("🟢 Ubuntu đã bật máy.")
            print("Jarvis: Discord resume notice sent.", flush=True)
            return
        except Exception as error:
            print("Jarvis: resume notice failed", type(error).__name__, flush=True)


async def after_resume(send_wol, get_channel):
    await asyncio.gather(wake_windows(send_wol), notify_resume(get_channel), refresh_deskflow())


async def consume_events(stream, send_wol, get_channel):
    active = None
    sleeping = None
    try:
        async for line in stream:
            if line.strip().endswith(b'org.freedesktop.login1.Manager.PrepareForSleep (true,)'):
                sleeping = True
            elif line.strip().endswith(b'org.freedesktop.login1.Manager.PrepareForSleep (false,)'):
                if sleeping is False:
                    continue
                sleeping = False
                record_resume()
                print("Jarvis: Ubuntu resumed.", flush=True)
                active = asyncio.create_task(after_resume(send_wol, get_channel))
                continue
            else:
                continue
            # Cancel outstanding network retries before another sleep cycle.
            if active is not None:
                active.cancel()
                await asyncio.gather(active, return_exceptions=True)
                active = None
    finally:
        if active is not None:
            active.cancel()
            await asyncio.gather(active, return_exceptions=True)


async def watch_resume(send_wol, get_channel):
    while True:
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                "/usr/bin/gdbus", "monitor", "--system", "--dest",
                "org.freedesktop.login1", "--object-path", "/org/freedesktop/login1",
                stdout=asyncio.subprocess.PIPE,
            )
            await consume_events(process.stdout, send_wol, get_channel)
        except OSError as error:
            print("Jarvis: resume monitor failed", type(error).__name__, flush=True)
        finally:
            if process is not None and process.returncode is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                await process.wait()
        await asyncio.sleep(5)
