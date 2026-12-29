"""Debounced sound playback via paplay with mute and linear volume control."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Callable, Optional

from .constants import SOUND_COOLDOWNS, SOUND_DIR, SOUND_FILES

PAPLAY_MAX_VOLUME = 65536


def percent_to_paplay_volume(volume_pct: int) -> int:
    """Convert 0..100 percentage into paplay's 0..65536 linear range."""
    clamped = max(0, min(100, int(volume_pct)))
    return int(round((clamped / 100.0) * PAPLAY_MAX_VOLUME))


class SoundManager:
    """Safe, debounced audio wrapper with zero crashes when audio is absent."""

    def __init__(
        self,
        sound_dir: str = SOUND_DIR,
        enabled: bool = True,
        volume: int = 75,
        runner: Optional[Callable[..., object]] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.sound_dir = sound_dir
        self.enabled = bool(enabled)
        self.volume = max(0, min(100, int(volume)))
        self._clock = clock
        self._last_played: dict[str, float] = {}
        self._paplay_path = shutil.which("paplay")
        self._runner = runner

    @property
    def available(self) -> bool:
        return self._runner is not None or self._paplay_path is not None

    def configure(self, enabled: bool, volume: int) -> None:
        self.enabled = bool(enabled)
        self.volume = max(0, min(100, int(volume)))

    def build_command(self, name: str) -> Optional[list[str]]:
        filename = SOUND_FILES.get(name)
        if not filename:
            return None
        path = os.path.join(self.sound_dir, filename)
        if not os.path.isfile(path):
            return None
        exe = self._paplay_path or "paplay"
        return [exe, f"--volume={percent_to_paplay_volume(self.volume)}", path]

    def play(self, name: str) -> bool:
        if not self.enabled or self.volume <= 0 or not self.available:
            return False

        now = self._clock()
        cooldown = SOUND_COOLDOWNS.get(name, 0.12)
        last = self._last_played.get(name)
        if last is not None and (now - last) < cooldown:
            return False

        cmd = self.build_command(name)
        if cmd is None:
            return False

        self._last_played[name] = now
        try:
            if self._runner is not None:
                self._runner(cmd)
            else:
                subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return True
        except OSError:
            return False
