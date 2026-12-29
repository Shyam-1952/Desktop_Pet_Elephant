"""Non-intrusive water reminder scheduler and daily hydration tracker."""

from __future__ import annotations

import datetime
import shutil
import subprocess
import time
from typing import Callable, Optional

from .config import PetConfig
from .constants import REMINDER_DEFAULT_TEXT, REMINDER_DISPLAY_TICKS


class WaterReminderController:
    """Tracks scheduled water reminders, snoozes, and daily hydration progress."""

    def __init__(
        self,
        config: PetConfig,
        on_save: Optional[Callable[[], None]] = None,
        clock: Callable[[], float] = time.time,
        localtime_fn: Callable[[], time.struct_time] = time.localtime,
        today_fn: Optional[Callable[[], str]] = None,
        notifier: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.config = config
        self._on_save = on_save
        self._clock = clock
        self._localtime_fn = localtime_fn
        self._today_fn = today_fn or (lambda: datetime.date.today().isoformat())
        self._notifier = notifier
        self._notify_send = shutil.which("notify-send")

        self.last_slot: Optional[tuple[int, int]] = None
        self.snooze_until: float = 0.0
        self.prompt_active: bool = False
        self.prompt_ticks_left: int = 0
        self.text: str = REMINDER_DEFAULT_TEXT
        self.paused: bool = False

    def _save(self) -> None:
        if self._on_save is not None:
            self._on_save()

    def send_notification(self, title: str, body: str) -> bool:
        if self._notifier is not None:
            self._notifier(title, body)
            return True
        if not self._notify_send:
            return False
        try:
            subprocess.Popen(
                [self._notify_send, "-i", "dialog-information", title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            return False

    def check_date_rollover(self) -> bool:
        rolled = self.config.roll_water_date(self._today_fn())
        if rolled:
            self._save()
        return rolled

    def should_trigger(self, busy: bool, sleeping: bool) -> bool:
        """Return True if a scheduled or snoozed reminder should fire right now."""
        self.check_date_rollover()
        if not self.config.reminders_enabled or self.paused:
            return False
        if busy or sleeping or self.prompt_active:
            return False

        now_ts = self._clock()
        if self.snooze_until > 0.0:
            if now_ts >= self.snooze_until:
                self.snooze_until = 0.0
                return True
            return False

        now = self._localtime_fn()
        slot = (now.tm_hour, now.tm_min)
        interval = max(1, int(self.config.reminder_interval_min))
        if now.tm_min % interval == 0 and slot != self.last_slot:
            self.last_slot = slot
            return True
        return False

    def trigger(self, notify: bool = True, duration_ticks: int = REMINDER_DISPLAY_TICKS) -> None:
        """Activate the inline water reminder bubble and optional notification."""
        self.check_date_rollover()
        self.snooze_until = 0.0
        self.prompt_active = True
        self.prompt_ticks_left = max(1, int(duration_ticks))

        count = self.config.water_count_today
        goal = self.config.daily_water_goal
        if count >= goal:
            self.text = f"Water break! ({count}/{goal} today)"
        else:
            self.text = "Time for water!"

        if notify:
            self.send_notification(
                "Water break!",
                f"Your desktop elephant says: drink some water \U0001F4A7 ({count}/{goal} today)",
            )

    def tick_prompt(self, sleeping: bool) -> bool:
        """Advance inline prompt timer. Returns True if it auto-dismissed."""
        if not self.prompt_active or sleeping:
            return False
        self.prompt_ticks_left -= 1
        if self.prompt_ticks_left <= 0:
            # Gentle auto-snooze if ignored (doesn't nag immediately)
            self.prompt_active = False
            self.prompt_ticks_left = 0
            return True
        return False

    def confirm_drank(self) -> tuple[int, int, bool]:
        """Record a cup of water drunk today. Returns (count, goal, hit_goal)."""
        self.check_date_rollover()
        self.prompt_active = False
        self.prompt_ticks_left = 0
        self.snooze_until = 0.0

        self.config.water_count_today += 1
        self._save()
        count = self.config.water_count_today
        goal = self.config.daily_water_goal
        return (count, goal, count == goal)

    def snooze(self) -> int:
        """Dismiss prompt and snooze for configured minutes."""
        self.prompt_active = False
        self.prompt_ticks_left = 0
        minutes = max(1, int(self.config.reminder_snooze_min))
        self.snooze_until = self._clock() + (minutes * 60)
        return minutes

    def dismiss(self) -> None:
        self.prompt_active = False
        self.prompt_ticks_left = 0

    def reset_today(self) -> None:
        self.config.water_date = self._today_fn()
        self.config.water_count_today = 0
        self._save()

    def progress_label(self) -> str:
        self.check_date_rollover()
        return f"{self.config.water_count_today} / {self.config.daily_water_goal} cups today"
