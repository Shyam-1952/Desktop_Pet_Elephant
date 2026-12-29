"""Built-in Focus / Pomodoro timer controller (pure Python, no GTK dependency)."""

from __future__ import annotations

import time
from typing import Callable, Optional


class FocusTimer:
    """Tracks focus and break countdown sessions."""

    MODE_IDLE = "idle"
    MODE_FOCUS = "focus"
    MODE_BREAK = "break"

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.mode: str = self.MODE_IDLE
        self.duration_sec: float = 0.0
        self.end_time: float = 0.0

    @property
    def active(self) -> bool:
        return self.mode != self.MODE_IDLE

    @property
    def is_focusing(self) -> bool:
        return self.mode == self.MODE_FOCUS

    def start(self, minutes: int, mode: str = MODE_FOCUS) -> None:
        self.mode = mode
        self.duration_sec = max(1.0, float(minutes) * 60.0)
        self.end_time = self._clock() + self.duration_sec

    def stop(self) -> None:
        self.mode = self.MODE_IDLE
        self.duration_sec = 0.0
        self.end_time = 0.0

    def remaining_sec(self) -> float:
        if not self.active:
            return 0.0
        return max(0.0, self.end_time - self._clock())

    def progress(self) -> float:
        """Return completion fraction in [0.0, 1.0]."""
        if not self.active or self.duration_sec <= 0:
            return 0.0
        return max(0.0, min(1.0, 1.0 - (self.remaining_sec() / self.duration_sec)))

    def formatted_remaining(self) -> str:
        secs = int(round(self.remaining_sec()))
        mins, rem = divmod(max(0, secs), 60)
        return f"{mins:02d}:{rem:02d}"

    def poll_completed(self) -> Optional[str]:
        """If the active session finished, reset to idle and return its finished mode."""
        if not self.active:
            return None
        if self._clock() >= self.end_time:
            finished = self.mode
            self.stop()
            return finished
        return None
