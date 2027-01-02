"""Lightweight background poller for desktop idle time, MPRIS media, battery & fullscreen."""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import threading
from typing import Optional

_UINT64_RE = re.compile(r"uint64\s+(\d+)")
_WINDOW_ID_RE = re.compile(r"0x[0-9a-fA-F]+")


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


def query_media_track() -> tuple[bool, str]:
    """Return (is_playing, track_title) using playerctl when available."""
    playerctl = shutil.which("playerctl")
    if playerctl:
        try:
            out = subprocess.check_output(
                [playerctl, "metadata", "--format", "{{status}}|{{title}}"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.0,
            ).strip()
            if "|" in out:
                status, title = out.split("|", 1)
                playing = "Playing" in status
                return (playing, title.strip()[:48] if playing else "")
        except (OSError, subprocess.SubprocessError):
            # Fall back to simple status query (e.g. player exposes status but no metadata)
            return (query_media_playing(), "")
    return (query_media_playing(), "")


def query_battery_status(power_supply_dir: str = "/sys/class/power_supply") -> tuple[Optional[int], Optional[bool]]:
    """Return (percent 0..100, is_charging) from sysfs, or (None, None) on desktops."""
    if not os.path.isdir(power_supply_dir):
        return (None, None)
    try:
        candidates = sorted(glob.glob(os.path.join(power_supply_dir, "BAT*")))
    except OSError:
        return (None, None)
    for bat in candidates:
        cap_path = os.path.join(bat, "capacity")
        status_path = os.path.join(bat, "status")
        try:
            with open(cap_path, "r", encoding="utf-8") as fh:
                pct = max(0, min(100, int(fh.read().strip())))
        except (OSError, ValueError):
            continue
        charging: Optional[bool] = None
        try:
            with open(status_path, "r", encoding="utf-8") as fh:
                st = fh.read().strip().lower()
            if st in ("charging", "full"):
                charging = True
            elif st in ("discharging", "not charging"):
                charging = False
        except OSError:
            pass
        return (pct, charging)
    return (None, None)


def query_fullscreen_active() -> bool:
    """Best-effort check whether the active X11 window is fullscreen (returns False if unavailable)."""
    xprop = shutil.which("xprop")
    if not xprop:
        return False
    try:
        root_out = subprocess.check_output(
            [xprop, "-root", "_NET_ACTIVE_WINDOW"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.0,
        )
        match = _WINDOW_ID_RE.search(root_out)
        if not match or int(match.group(0), 16) == 0:
            return False
        win_id = match.group(0)
        state_out = subprocess.check_output(
            [xprop, "-id", win_id, "_NET_WM_STATE"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.0,
        )
        return "_NET_WM_STATE_FULLSCREEN" in state_out
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


class EnvironmentMonitor:
    """Runs idle, music, battery & fullscreen checks on a daemon thread so tick() never blocks."""

    def __init__(self, interval_sec: float = 5.0) -> None:
        self._interval = max(1.0, interval_sec)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._idle_ms: Optional[int] = None
        self._music_playing: bool = False
        self._music_track: str = ""
        self._battery_percent: Optional[int] = None
        self._battery_charging: Optional[bool] = None
        self._fullscreen_active: bool = False
        self.check_idle = True
        self.check_music = True
        self.check_battery = True
        self.check_fullscreen = True

    @property
    def idle_ms(self) -> Optional[int]:
        with self._lock:
            return self._idle_ms

    @property
    def music_playing(self) -> bool:
        with self._lock:
            return self._music_playing

    @property
    def music_track(self) -> str:
        with self._lock:
            return self._music_track

    @property
    def battery_percent(self) -> Optional[int]:
        with self._lock:
            return self._battery_percent

    @property
    def battery_charging(self) -> Optional[bool]:
        with self._lock:
            return self._battery_charging

    @property
    def fullscreen_active(self) -> bool:
        with self._lock:
            return self._fullscreen_active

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
            playing, track = query_media_track() if self.check_music else (False, "")
            bat_pct, bat_chg = query_battery_status() if self.check_battery else (None, None)
            fullscreen = query_fullscreen_active() if self.check_fullscreen else False
            with self._lock:
                self._idle_ms = idle_val
                self._music_playing = playing
                self._music_track = track
                self._battery_percent = bat_pct
                self._battery_charging = bat_chg
                self._fullscreen_active = fullscreen
            self._stop.wait(self._interval)
