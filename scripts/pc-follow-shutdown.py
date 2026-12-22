"""Follow a confirmed Windows shutdown while sharing input over Deskflow."""

import asyncio
import base64
import os
import socket
import subprocess
import time


WINDOWS_WATCHER = r"""
$ErrorActionPreference = 'Stop'
$query = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new(
    'System', [System.Diagnostics.Eventing.Reader.PathType]::LogName,
    "*[System[Provider[@Name='User32'] and EventID=1074]]")
$watcher = [System.Diagnostics.Eventing.Reader.EventLogWatcher]::new($query)
Register-ObjectEvent $watcher EventRecordWritten -SourceIdentifier JarvisShutdown | Out-Null
$watcher.Enabled = $true
[Console]::WriteLine('JARVIS_READY')
while ($true) {
    $event = Wait-Event -SourceIdentifier JarvisShutdown
    $record = $event.SourceEventArgs.EventRecord
    if ($null -ne $record) {
        # Direct Discord commands handle Ubuntu themselves after SSH succeeds.
        if ($record.Properties[5].Value -ne 'Jarvis-Discord-local-action' -and
            $record.Properties[4].Value -in @('power off', 'shutdown', 'shut down')) {
            [Console]::WriteLine('JARVIS_SHUTDOWN')
        }
        $record.Dispose()
    }
    Remove-Event -EventIdentifier $event.EventIdentifier
}
"""

POLL_SECONDS = 2
RECENT_CONNECTION_SECONDS = 6
DISCONNECT_SECONDS = 2
SHUTDOWN_WINDOW_SECONDS = 60


def deskflow_connected(address):
    result = subprocess.check_output(
        ["/usr/bin/ss", "-Htnp", "state", "established",
         f"( dst {address} and dport = :24800 )"],
        text=True, timeout=POLL_SECONDS,
    )
    return '"deskflow-core"' in result


def windows_ssh_listening(address):
    try:
        with socket.create_connection((address, 22), timeout=1):
            return True
    except OSError:
        return False


def request_suspend():
    print("Windows shutdown and Deskflow disconnect confirmed. Requesting suspend.")
    result = subprocess.run(
        ["/usr/bin/systemctl", "--no-block", "suspend"],
        timeout=10, check=False,
    )
    if result.returncode:
        print("Ubuntu rejected the automatic suspend request.")


async def monitor_connection(process, address):
    last_connected = float("-inf")
    disconnected_since = None
    shutdown_deadline = None
    eof = False
    while True:
        now = time.monotonic()
        if deskflow_connected(address):
            last_connected = now
            disconnected_since = None
        elif disconnected_since is None:
            disconnected_since = now

        if shutdown_deadline is not None:
            if now >= shutdown_deadline:
                print("Windows shutdown confirmation expired.")
                shutdown_deadline = None
            elif disconnected_since is not None and now - disconnected_since >= DISCONNECT_SECONDS:
                if not windows_ssh_listening(address):
                    request_suspend()
                    return

        if eof:
            if shutdown_deadline is None:
                return False
            await asyncio.sleep(POLL_SECONDS)
            continue

        try:
            line = await asyncio.wait_for(process.stdout.readline(), timeout=POLL_SECONDS)
        except asyncio.TimeoutError:
            continue
        eof = not line
        message = line.strip()
        if message == b"JARVIS_READY":
            print(f"Listening for shutdown events from Windows at {address}.")
        if message == b"JARVIS_SHUTDOWN" and time.monotonic() - last_connected <= RECENT_CONNECTION_SECONDS:
            print("Windows requested shutdown. Waiting for Deskflow to disconnect.")
            shutdown_deadline = time.monotonic() + SHUTDOWN_WINDOW_SECONDS


async def main():
    host = os.environ["PC_SSH_HOST"]
    user = os.environ["PC_SSH_USER"]
    command = base64.b64encode(WINDOWS_WATCHER.encode("utf-16-le")).decode("ascii")
    while True:
        process = None
        try:
            address = socket.gethostbyname(host)
            # Connect by the address used for the Deskflow check, and authenticate
            # the Windows host against the name already pinned in known_hosts.
            process = await asyncio.create_subprocess_exec(
                "/usr/bin/ssh", "-4", "-n", "-T", "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=4", "-o", "ServerAliveInterval=4",
                "-o", "ServerAliveCountMax=2", "-o", "StrictHostKeyChecking=yes",
                "-o", f"HostKeyAlias={host}", "-l", user, "--", address,
                "powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command,
                stdout=asyncio.subprocess.PIPE,
            )
            await monitor_connection(process, address)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"Waiting to reconnect to Windows: {error}")
        finally:
            if process is not None and process.returncode is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                await process.wait()
        await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main())
