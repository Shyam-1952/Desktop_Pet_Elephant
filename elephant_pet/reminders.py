"""Non-intrusive water & break reminder scheduler with quiet hours and history."""

from __future__ import annotations

import datetime
import shutil
import subprocess
import time
from typing import Callable, Optional

from .config import PetConfig, is_in_quiet_hours
from .constants import BREAK_MESSAGES, REMINDER_DEFAULT_TEXT, REMINDER_DISPLAY_TICKS


class WaterReminderController:
    """Tracks scheduled water/break reminders, quiet hours, snoozes, and daily progress."""

    KIND_WATER = "water"
    KIND_BREAK = "break"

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

        self.last_water_slot: Optional[tuple[int, int]] = None
        self.last_break_slot: Optional[tuple[int, int]] = None
        self._break_msg_idx: int = 0
        self.snooze_until: float = 0.0
        self.prompt_active: bool = False
        self.prompt_kind: str = self.KIND_WATER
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

    def in_quiet_hours(self) -> bool:
        if not self.config.quiet_hours_enabled:
            return False
        now = self._localtime_fn()
        return is_in_quiet_hours(
            now.tm_hour, self.config.quiet_start_hour, self.config.quiet_end_hour
        )

    def poll_due_kind(self, busy: bool, sleeping: bool, focusing: bool = False) -> Optional[str]:
        """Return 'water' or 'break' if a reminder is due right now, else None."""
        self.check_date_rollover()
        if self.paused or busy or sleeping or focusing or self.prompt_active:
            return None
        if self.in_quiet_hours():
            return None

        now_ts = self._clock()
        now = self._localtime_fn()
        slot = (now.tm_hour, now.tm_min)
        water_elapsed = (
            self.config.water_schedule_elapsed_min(now.tm_hour, now.tm_min)
            if self.config.water_schedule_enabled
            else now.tm_min
        )

        if self.snooze_until > 0.0:
            if now_ts >= self.snooze_until and (
                not self.config.water_schedule_enabled or water_elapsed is not None
            ):
                self.snooze_until = 0.0
                return self.KIND_WATER
            if now_ts < self.snooze_until:
                return None

        if self.config.reminders_enabled and water_elapsed is not None:
            interval = max(1, int(self.config.reminder_interval_min))
            if water_elapsed % interval == 0 and slot != self.last_water_slot:
                self.last_water_slot = slot
                return self.KIND_WATER

        if self.config.break_reminders_enabled:
            b_interval = max(1, int(self.config.break_interval_min))
            if now.tm_min % b_interval == 0 and slot != self.last_break_slot:
                self.last_break_slot = slot
                return self.KIND_BREAK

        return None

    def should_trigger(self, busy: bool, sleeping: bool, focusing: bool = False) -> bool:
        """Backward-compatible helper returning True when a water reminder is due."""
        return self.poll_due_kind(busy=busy, sleeping=sleeping, focusing=focusing) == self.KIND_WATER

    def trigger(
        self,
        notify: bool = True,
        duration_ticks: int = REMINDER_DISPLAY_TICKS,
        kind: str = KIND_WATER,
    ) -> None:
        self.check_date_rollover()
        self.snooze_until = 0.0
        self.prompt_active = True
        self.prompt_kind = kind
        # 0 means persistent: stay visible until the user clicks Drank / Done / Snooze / Later.
        self.prompt_ticks_left = max(0, int(duration_ticks))

        if kind == self.KIND_BREAK:
            if self.config.custom_break_message:
                msg = self.config.custom_break_message
            else:
                msg = BREAK_MESSAGES[self._break_msg_idx % len(BREAK_MESSAGES)]
                self._break_msg_idx += 1
            self.text = msg
            if notify:
                self.send_notification("Quick break!", msg)
            return

        count = self.config.water_count_today
        goal = self.config.daily_water_goal
        if self.config.custom_water_message:
            self.text = self.config.custom_water_message
        elif count >= goal:
            self.text = f"Water break! ({count}/{goal})"
        else:
            self.text = REMINDER_DEFAULT_TEXT

        if notify:
            self.send_notification(
                "Water break!",
                f"{self.text} ({count}/{goal} today)",
            )

    def tick_prompt(self, sleeping: bool) -> bool:
        if not self.prompt_active or sleeping or self.prompt_ticks_left <= 0:
            return False
        self.prompt_ticks_left -= 1
        if self.prompt_ticks_left <= 0:
            self.prompt_active = False
            self.prompt_ticks_left = 0
            return True
        return False

    def confirm_drank(self) -> tuple[int, int, bool]:
        self.check_date_rollover()
        self.prompt_active = False
        self.prompt_ticks_left = 0
        self.snooze_until = 0.0

        self.config.water_count_today += 1
        self.config.sync_today_history()
        self._save()
        count = self.config.water_count_today
        goal = self.config.daily_water_goal
        return (count, goal, count == goal)

    def confirm_break_done(self) -> None:
        self.prompt_active = False
        self.prompt_ticks_left = 0
        self.snooze_until = 0.0

    def snooze(self) -> int:
        self.prompt_active = False
        self.prompt_ticks_left = 0
        minutes = max(1, int(self.config.reminder_snooze_min))
        if self.prompt_kind == self.KIND_WATER:
            self.snooze_until = self._clock() + (minutes * 60)
        return minutes

    def dismiss(self) -> None:
        self.prompt_active = False
        self.prompt_ticks_left = 0

    def undo_last_water(self) -> tuple[int, int]:
        """Decrement today's cup count by 1 (floored at 0)."""
        self.check_date_rollover()
        if self.config.water_count_today > 0:
            self.config.water_count_today -= 1
            self.config.sync_today_history()
            self._save()
        return (self.config.water_count_today, self.config.daily_water_goal)

    def adjust_today(self, delta: int) -> tuple[int, int]:
        self.check_date_rollover()
        self.config.water_count_today = max(0, self.config.water_count_today + int(delta))
        self.config.sync_today_history()
        self._save()
        return (self.config.water_count_today, self.config.daily_water_goal)

    def reset_today(self) -> None:
        self.config.water_date = self._today_fn()
        self.config.water_count_today = 0
        self.config.sync_today_history()
        self._save()

    def progress_label(self) -> str:
        self.check_date_rollover()
        streak = self.config.current_streak(self._today_fn())
        vol = self.config.format_volume_ml(self.config.water_count_today)
        base = f"{self.config.water_count_today} / {self.config.daily_water_goal} cups ({vol})"
        return f"{base} · {streak}d streak" if streak >= 2 else base

    def weekly_summary_text(self) -> str:
        s = self.config.weekly_summary(self._today_fn())
        vol = self.config.format_volume_ml(int(s["total_cups"]))
        return (
            f"7-day total: {s['total_cups']} cups / {vol} "
            f"(avg {s['avg_cups']}/day), "
            f"goal hit {s['days_hit_goal']}/7 days, "
            f"streak: {s['streak']}d (best {s['best_streak']}d)"
        )

    def send_weekly_summary(self, force: bool = False) -> bool:
        today_str = self._today_fn()
        try:
            today = datetime.date.fromisoformat(today_str)
        except ValueError:
            today = datetime.date.today()
        iso_year, iso_week, weekday = today.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"
        if not force:
            if weekday != 7 or self.config.last_weekly_summary_week == week_key:
                return False
        self.config.last_weekly_summary_week = week_key
        self._save()
        return self.send_notification("Weekly hydration summary", self.weekly_summary_text())
