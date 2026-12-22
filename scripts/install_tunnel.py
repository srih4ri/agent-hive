#!/usr/bin/env python3
"""Keep an SSH tunnel to a shared hive homeserver open in the background.

    python3 scripts/install_tunnel.py venus           # any ssh destination
    python3 scripts/install_tunnel.py --uninstall

127.0.0.1:8008 on this machine then reaches 127.0.0.1:8008 on the host, so
every hive default URL keeps working. launchd on macOS, a systemd user unit
on Linux; both restart ssh when it exits. The key must work without a
prompt. Stdlib-only, like setup.py.
"""
from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

LABEL = "claude-hive-tunnel"
PORT = 8008
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
UNIT = Path.home() / ".config" / "systemd" / "user" / f"{LABEL}.service"
LOG = Path.home() / ".claude-hive" / "logs" / "tunnel.log"


def ssh_command(host: str) -> list[str]:
    return [shutil.which("ssh") or "/usr/bin/ssh", "-N", "-T",
            "-o", "BatchMode=yes",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=3",
            "-o", "ControlMaster=no",
            "-o", "ControlPath=none",
            "-L", f"127.0.0.1:{PORT}:127.0.0.1:{PORT}", "--", host]


def plist(host: str) -> bytes:
    return plistlib.dumps({
        "Label": LABEL, "ProgramArguments": ssh_command(host),
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10,
        "StandardErrorPath": str(LOG)})


def unit(host: str) -> str:
    return (f"[Unit]\nDescription=SSH tunnel to the hive homeserver\n"
            f"StartLimitIntervalSec=0\n\n"
            f"[Service]\nExecStart={' '.join(ssh_command(host))}\n"
            f"Restart=always\nRestartSec=10\n\n"
            f"[Install]\nWantedBy=default.target\n")


def stop() -> None:
    if sys.platform == "darwin":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"],
                       capture_output=True)
        for _ in range(50):
            if subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"],
                              capture_output=True).returncode:
                return
            time.sleep(0.1)
    else:
        subprocess.run(["systemctl", "--user", "disable", "--now", LABEL],
                       capture_output=True)


def port_in_use() -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def answering(seconds: int = 30) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{PORT}/_matrix/client/versions", timeout=3) as r:
                return r.status == 200
        except OSError:
            time.sleep(1)
    return False


def install(host: str) -> None:
    probe = subprocess.run([ssh_command(host)[0], "-o", "BatchMode=yes",
                            "-o", "ConnectTimeout=10", "--", host, "true"],
                           capture_output=True, text=True)
    if probe.returncode:
        sys.exit(f"ssh to {host} fails without a prompt: {probe.stderr.strip()}")
    stop()
    if port_in_use():
        sys.exit(f"port {PORT} is already in use; stop the local hive-matrix "
                 f"container or other tunnel first")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        PLIST.write_bytes(plist(host))
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(PLIST)],
                       check=True)
    else:
        UNIT.parent.mkdir(parents=True, exist_ok=True)
        UNIT.write_text(unit(host))
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", LABEL], check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("host", nargs="?", help="ssh destination running the homeserver")
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    if args.uninstall:
        stop()
        PLIST.unlink(missing_ok=True)
        UNIT.unlink(missing_ok=True)
        print("tunnel removed")
        return 0
    if not args.host or args.host.startswith("-"):
        parser.error("an ssh destination is required")
    install(args.host)
    if not answering():
        print(f"tunnel installed, but no homeserver answers on port {PORT} (see {LOG})")
        return 1
    print(f"tunnel to {args.host} up: http://127.0.0.1:{PORT} answers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
