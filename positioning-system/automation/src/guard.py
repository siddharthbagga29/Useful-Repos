"""
Keeps scheduled runs from being lost, doubled or stuck.

launchd ticks every half hour. A tick does nothing unless the job is due, so a
morning lost to sleep, a dead network or a reboot is made up at the next tick.
Around the real run:
  lock        the daily and weekly jobs both start at login, and the sheet
              endpoint appends at "last row + 1", so two at once could
              overwrite each other
  caffeinate  a dark wake otherwise puts the Mac back to sleep mid-run
  time limit  launchd never starts a job whose last run is still hanging
  attempts    a fault that retrying cannot fix must not scrape all day
"""
from __future__ import annotations
import datetime as dt
import fcntl
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

MAX_ATTEMPTS = 4


def online(tries: int = 6, wait: float = 10) -> bool:
    for i in range(tries):
        try:
            socket.getaddrinfo("script.google.com", 443)
            return True
        except OSError:
            if i < tries - 1:
                time.sleep(wait)
    return False


def _attempts(f: Path, today: str) -> int:
    try:
        day, n = f.read_text().split()
        return int(n) if day == today else 0
    except (OSError, ValueError):
        return 0


def _give_up(name: str, minutes: float) -> None:
    print(f"{name}: stopped after {minutes:g} minutes without finishing", file=sys.stderr, flush=True)
    os._exit(1)


def run(name: str, job, skip_reason, state_dir: str, scheduled: bool, minutes: float = 25) -> int:
    """`skip_reason()` returns why the job is not due, or ''."""
    if scheduled and skip_reason():
        return 0
    timer = threading.Timer(minutes * 60, _give_up, (name, minutes))
    timer.daemon = True
    timer.start()
    try:
        with open(Path(state_dir) / "run.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if scheduled:
                if skip_reason():               # finished while this one waited
                    return 0
                f = Path(state_dir) / f"{name}_attempts"
                today = dt.date.today().isoformat()
                n = _attempts(f, today)
                if n >= MAX_ATTEMPTS:
                    return 0
                if not online():
                    print(f"{dt.datetime.now():%Y%m%d-%H%M} {name}: no network, will retry",
                          file=sys.stderr)
                    return 1
                f.write_text(f"{today} {n + 1}")    # counted first, so a crash counts
            if shutil.which("caffeinate"):
                subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
            return job()
    finally:
        timer.cancel()
