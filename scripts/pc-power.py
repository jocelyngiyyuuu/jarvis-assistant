"""Wake the Windows PC when the Jarvis volume becomes available."""

import argparse
import os
import re
import select
import socket
import sys
import time


def wait_for_mount(mount_point):
    # Open before checking so a mount between the check and poll wakes us up.
    with open("/proc/self/mounts", "rb") as mounts:
        poller = select.poll()
        poller.register(mounts, select.POLLPRI)
        if not os.path.ismount(mount_point):
            print(f"Waiting for Jarvis volume at {mount_point}", flush=True)
        while not os.path.ismount(mount_point):
            poller.poll()


def wake_pc():
    mac = bytes.fromhex(re.sub(r"[:-]", "", os.environ["WOL_PC_MAC"]))
    if len(mac) != 6:
        raise ValueError("WOL_PC_MAC must be a six-byte MAC address")
    target = (
        os.environ["WOL_BROADCAST"],
        int(os.environ.get("WOL_PORT", "9")),
    )
    packet = b"\xff" * 6 + mac * 16
    sent = 0
    last_error = None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for attempt in range(5):
            try:
                for _ in range(3):
                    client.sendto(packet, target)
                    sent += 1
            except OSError as error:
                last_error = error
            if attempt < 4:
                time.sleep(1)
    if not sent:
        raise last_error
    print(f"Sent {sent} Wake-on-LAN packets")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mount_point")
    args = parser.parse_args()
    try:
        wait_for_mount(args.mount_point)
        wake_pc()
    except (KeyError, ValueError, OSError) as error:
        print(f"Jarvis PC wake: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
