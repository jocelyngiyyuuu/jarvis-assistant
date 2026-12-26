"""Recreate Deskflow's Wayland clipboard session after returning from S3."""

import asyncio
from pathlib import Path
import subprocess
import time

from .wake_alarm import screen_locked

APP = "org.deskflow.deskflow"
FLATPAK = "/usr/bin/flatpak"


def instance():
    rows = subprocess.check_output(
        [FLATPAK, "ps", "--columns=application,instance"], text=True, timeout=4)
    for line in rows.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[0] == APP and fields[1].isdigit():
            return fields[1]
    return None


def reconnect(expected):
    # Don't reopen an app the user quit or replace a newly started session.
    if not expected or instance() != expected or screen_locked():
        return
    launcher = Path.home() / ".local/bin/deskflow-autostart"
    command = ["/bin/sh", str(launcher)] if launcher.is_file() else [FLATPAK, "run", APP]
    subprocess.run([FLATPAK, "kill", expected], check=True, timeout=6)
    for _ in range(25):
        current = instance()
        if current != expected:
            if current is not None:
                return
            break
        time.sleep(0.2)
    # Keep Deskflow independent of later Jarvis restarts.
    subprocess.run(["/usr/bin/systemd-run", "--user", "--collect", "--quiet",
                    "--unit=deskflow-resume-" + str(time.monotonic_ns()), *command],
                   check=True, timeout=8)
    print("Jarvis: restarted Deskflow after resume.", flush=True)


async def refresh_deskflow():
    try:
        previous = await asyncio.to_thread(instance)
        if not previous:
            return
        await asyncio.sleep(4)
        while await asyncio.to_thread(screen_locked):
            await asyncio.sleep(2)
        await asyncio.to_thread(reconnect, previous)
    except (OSError, subprocess.SubprocessError) as exc:
        print("Jarvis: Deskflow refresh failed", type(exc).__name__, flush=True)
