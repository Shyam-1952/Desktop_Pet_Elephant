"""Lightweight background poller for desktop idle time and MPRIS music playback."""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from typing import Optional

_UINT64_RE = re.compile(r"uint64\s+(\d+)")


def query_idle_ms() -> Optional[int]:
    """Return user idle time in milliseconds via Mutter IdleMonitor or xprintidle."""
    gdbus = shutil.which("gdbus")
    if gdbus:
        try:
            out = subprocess.check_output(
                [
                    gdbus,
                    "call",
                    "--session",
                    "--dest",
                    "org.gnome.Mutter.IdleMonitor",
                    "--object-path",
                    "/org/gnome/Mutter/IdleMonitor/Core",
                    "--method",
                    "org.gnome.Mutter.IdleMonitor.GetIdletime",
                ],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.5,
            )
            match = _UINT64_RE.search(out)
            if match:
                return int(match.group(1))
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    xprintidle = shutil.which("xprintidle")
    if xprintidle:
        try:
            out = subprocess.check_output([xprintidle], stderr=subprocess.DEVNULL, text=True, timeout=1.0)
            return int(out.strip())
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return None


def query_media_playing() -> bool:
    """Return True if an MPRIS media player reports PlaybackStatus == 'Playing'."""
    playerctl = shutil.which("playerctl")
    if playerctl:
        try:
            out = subprocess.check_output(
                [playerctl, "status"], stderr=subprocess.DEVNULL, text=True, timeout=1.0
            )
            return "Playing" in out
        except (OSError, subprocess.SubprocessError):
            return False

    gdbus = shutil.which("gdbus")
    if not gdbus:
        return False
    try:
        names = subprocess.check_output(
            [
                gdbus,
                "call",
                "--session",
                "--dest",
                "org.freedesktop.DBus",
                "--object-path",
                "/org/freedesktop/DBus",
                "--method",
                "org.freedesktop.DBus.ListNames",
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.5,
        )
        for player in re.findall(r"org\.mpris\.MediaPlayer2\.[^\s',\"]+", names):
            status = subprocess.check_output(
                [
                    gdbus,
                    "call",
                    "--session",
                    "--dest",
                    player,
                    "--object-path",
                    "/org/mpris/MediaPlayer2",
                    "--method",
                    "org.freedesktop.DBus.Properties.Get",
                    "org.mpris.MediaPlayer2.Player",
                    "PlaybackStatus",
                ],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.0,
            )
            if "Playing" in status:
                return True
    except (OSError, subprocess.SubprocessError):
        pass
    return False


class EnvironmentMonitor:
    """Runs idle & music checks on a daemon thread so tick() never blocks."""

    def __init__(self, interval_sec: float = 5.0) -> None:
        self._interval = max(1.0, interval_sec)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._idle_ms: Optional[int] = None
        self._music_playing: bool = False
        self.check_idle = True
        self.check_music = True

    @property
    def idle_ms(self) -> Optional[int]:
        with self._lock:
            return self._idle_ms

    @property
    def music_playing(self) -> bool:
        with self._lock:
            return self._music_playing

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            idle_val = query_idle_ms() if self.check_idle else None
            playing = query_media_playing() if self.check_music else False
            with self._lock:
                self._idle_ms = idle_val
                self._music_playing = playing
            self._stop.wait(self._interval)
