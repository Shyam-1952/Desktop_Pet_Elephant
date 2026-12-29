"""Persistent JSON configuration, XP levels, hotkeys, custom prompts, and CSV export."""

from __future__ import annotations

import csv
import datetime
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from .constants import (
    MAX_LEVEL,
    OUTFIT_UNLOCK_LEVEL,
    VALID_OUTFITS,
    VALID_PET_STYLES,
    VALID_THEMES,
)

MAX_HISTORY_DAYS = 30
VALID_HOTKEYS = tuple(f"f{i}" for i in range(1, 13)) + ("",)


def default_config_path() -> str:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = xdg if xdg else os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "desktop-pet-elephant", "config.json")


def _today_str() -> str:
    return datetime.date.today().isoformat()


def _clamp(value: Any, lo: float, hi: float, fallback: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return fallback
    if num != num:
        return fallback
    return max(lo, min(hi, num))


def _clamp_int(value: Any, lo: int, hi: int, fallback: int) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return fallback
    return max(lo, min(hi, num))


def _as_bool(value: Any, fallback: bool) -> bool:
    return value if isinstance(value, bool) else fallback


def _clean_hotkey(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    cleaned = value.strip().lower()
    return cleaned if cleaned in VALID_HOTKEYS else fallback


def is_in_quiet_hours(hour: int, start_hour: int, end_hour: int) -> bool:
    h = hour % 24
    s = start_hour % 24
    e = end_hour % 24
    if s == e:
        return False
    if s < e:
        return s <= h < e
    return h >= s or h < e


def xp_threshold_for_level(level: int) -> int:
    """Cumulative XP needed to reach a given level (1 -> 0, 2 -> 60, 3 -> 140, ...)."""
    lv = max(1, min(MAX_LEVEL, int(level)))
    total = 0
    for step in range(1, lv):
        total += 40 + step * 20
    return total


@dataclass
class PetConfig:
    """Validated user preferences, XP progression, and hydration progress."""

    # Appearance & movement
    pet_style: str = "photo"
    draw_scale: float = 2.0
    walk_speed: float = 0.65
    theme: str = "classic"
    outfit: str = "none"
    seasonal_outfits: bool = False
    show_tilakam: bool = True
    show_jewelry: bool = True
    remember_position: bool = True
    last_x: Optional[int] = None
    last_y: Optional[int] = None
    monitor_mode: str = "primary"

    # Smart desktop awareness
    auto_sleep_enabled: bool = True
    auto_sleep_min: int = 10
    music_vibe_enabled: bool = True

    # Audio
    sounds_enabled: bool = True
    volume: int = 75

    # Screenshot & configurable hotkeys
    auto_hide_on_printscreen: bool = True
    hotkey_toggle: str = "f9"
    hotkey_log_water: str = "f10"
    hotkey_focus: str = "f8"
    hotkey_toss_ball: str = "f7"
    hotkey_ghost: str = "f6"

    # Layout, opacity & UX polish (v5.0)
    opacity: float = 1.0  # 0.4..1.0
    bottom_margin: int = 52  # Sits cleanly above Ubuntu dock by default
    edge_margin: int = 8
    snap_to_edges: bool = True
    quick_bar_enabled: bool = False
    onboarding_done: bool = False

    # Water & break reminders
    reminders_enabled: bool = True
    reminder_interval_min: int = 30
    reminder_snooze_min: int = 5
    daily_water_goal: int = 8
    custom_water_message: str = ""
    break_reminders_enabled: bool = False
    break_interval_min: int = 45
    custom_break_message: str = ""
    quiet_hours_enabled: bool = False
    quiet_start_hour: int = 22
    quiet_end_hour: int = 8
    last_weekly_summary_week: str = ""

    # XP & friendship progression
    pet_xp: int = 0

    # Hydration stats & history (ISO date -> cups)
    water_count_today: int = 0
    water_date: str = ""
    water_history: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.sanitize()

    def sanitize(self) -> None:
        if self.pet_style not in VALID_PET_STYLES:
            self.pet_style = "photo"
        self.draw_scale = round(_clamp(self.draw_scale, 1.0, 3.0, 2.0), 2)
        self.walk_speed = round(_clamp(self.walk_speed, 0.25, 2.5, 0.65), 2)
        if self.theme not in VALID_THEMES:
            self.theme = "classic"
        if self.outfit not in VALID_OUTFITS:
            self.outfit = "none"
        self.seasonal_outfits = _as_bool(self.seasonal_outfits, False)
        self.show_tilakam = _as_bool(self.show_tilakam, True)
        self.show_jewelry = _as_bool(self.show_jewelry, True)
        self.remember_position = _as_bool(self.remember_position, True)

        if not isinstance(self.monitor_mode, str) or not self.monitor_mode:
            self.monitor_mode = "primary"
        elif self.monitor_mode not in ("primary", "all"):
            try:
                idx = int(self.monitor_mode)
                self.monitor_mode = str(max(0, idx))
            except ValueError:
                self.monitor_mode = "primary"

        for attr in ("last_x", "last_y"):
            val = getattr(self, attr)
            if val is not None:
                try:
                    setattr(self, attr, int(val))
                except (TypeError, ValueError):
                    setattr(self, attr, None)

        self.auto_sleep_enabled = _as_bool(self.auto_sleep_enabled, True)
        self.auto_sleep_min = _clamp_int(self.auto_sleep_min, 1, 120, 10)
        self.music_vibe_enabled = _as_bool(self.music_vibe_enabled, True)

        self.sounds_enabled = _as_bool(self.sounds_enabled, True)
        self.volume = _clamp_int(self.volume, 0, 100, 75)
        self.auto_hide_on_printscreen = _as_bool(self.auto_hide_on_printscreen, True)
        self.hotkey_toggle = _clean_hotkey(self.hotkey_toggle, "f9")
        self.hotkey_log_water = _clean_hotkey(self.hotkey_log_water, "f10")
        self.hotkey_focus = _clean_hotkey(self.hotkey_focus, "f8")
        self.hotkey_toss_ball = _clean_hotkey(self.hotkey_toss_ball, "f7")
        self.hotkey_ghost = _clean_hotkey(self.hotkey_ghost, "f6")

        self.opacity = round(_clamp(self.opacity, 0.4, 1.0, 1.0), 2)
        self.bottom_margin = _clamp_int(self.bottom_margin, 0, 160, 52)
        self.edge_margin = _clamp_int(self.edge_margin, 0, 80, 8)
        self.snap_to_edges = _as_bool(self.snap_to_edges, True)
        self.quick_bar_enabled = _as_bool(self.quick_bar_enabled, False)
        self.onboarding_done = _as_bool(self.onboarding_done, False)

        self.reminders_enabled = _as_bool(self.reminders_enabled, True)
        self.reminder_interval_min = _clamp_int(self.reminder_interval_min, 5, 180, 30)
        self.reminder_snooze_min = _clamp_int(self.reminder_snooze_min, 1, 60, 5)
        self.daily_water_goal = _clamp_int(self.daily_water_goal, 1, 24, 8)
        self.custom_water_message = (
            self.custom_water_message.strip()[:48]
            if isinstance(self.custom_water_message, str)
            else ""
        )
        self.break_reminders_enabled = _as_bool(self.break_reminders_enabled, False)
        self.break_interval_min = _clamp_int(self.break_interval_min, 10, 180, 45)
        self.custom_break_message = (
            self.custom_break_message.strip()[:48]
            if isinstance(self.custom_break_message, str)
            else ""
        )
        self.quiet_hours_enabled = _as_bool(self.quiet_hours_enabled, False)
        self.quiet_start_hour = _clamp_int(self.quiet_start_hour, 0, 23, 22)
        self.quiet_end_hour = _clamp_int(self.quiet_end_hour, 0, 23, 8)
        if not isinstance(self.last_weekly_summary_week, str):
            self.last_weekly_summary_week = ""

        self.pet_xp = _clamp_int(self.pet_xp, 0, 1_000_000, 0)
        self.water_count_today = _clamp_int(self.water_count_today, 0, 200, 0)
        if not isinstance(self.water_date, str) or not self.water_date:
            self.water_date = _today_str()

        cleaned: dict[str, int] = {}
        if isinstance(self.water_history, dict):
            for k, v in self.water_history.items():
                if not isinstance(k, str):
                    continue
                try:
                    datetime.date.fromisoformat(k)
                except ValueError:
                    continue
                cleaned[k] = _clamp_int(v, 0, 200, 0)
        self.water_history = cleaned
        self._prune_history()

    # ------------------------------------------------------------------
    # XP & unlockables
    # ------------------------------------------------------------------
    def pet_level(self) -> int:
        lv = 1
        while lv < MAX_LEVEL and self.pet_xp >= xp_threshold_for_level(lv + 1):
            lv += 1
        return lv

    def xp_progress(self) -> tuple[int, int, float]:
        """Return (xp_into_level, xp_needed_for_next, fraction 0..1)."""
        lv = self.pet_level()
        if lv >= MAX_LEVEL:
            return (0, 0, 1.0)
        cur_floor = xp_threshold_for_level(lv)
        nxt_floor = xp_threshold_for_level(lv + 1)
        span = max(1, nxt_floor - cur_floor)
        into = max(0, self.pet_xp - cur_floor)
        return (into, span, min(1.0, into / span))

    def add_xp(self, amount: int) -> tuple[int, bool]:
        """Add friendship XP. Returns (new_level, leveled_up)."""
        old_lv = self.pet_level()
        self.pet_xp = max(0, self.pet_xp + max(0, int(amount)))
        new_lv = self.pet_level()
        return (new_lv, new_lv > old_lv)

    def set_day_cups(self, date_str: str, cups: int) -> None:
        """Manually adjust a specific day's water count (e.g. chart click or +/-)."""
        clamped = _clamp_int(cups, 0, 200, 0)
        if date_str == self.water_date:
            self.water_count_today = clamped
        self.water_history[date_str] = clamped
        self._prune_history()

    def is_outfit_unlocked(self, outfit: str) -> bool:
        req = OUTFIT_UNLOCK_LEVEL.get(outfit, 1)
        return self.pet_level() >= req

    # ------------------------------------------------------------------
    # Hydration history, weekly summary & CSV export
    # ------------------------------------------------------------------
    def _prune_history(self) -> None:
        if len(self.water_history) <= MAX_HISTORY_DAYS:
            return
        keep_keys = sorted(self.water_history.keys())[-MAX_HISTORY_DAYS:]
        self.water_history = {k: self.water_history[k] for k in keep_keys}

    def sync_today_history(self) -> None:
        self.water_history[self.water_date] = self.water_count_today
        self._prune_history()

    def roll_water_date(self, today: Optional[str] = None) -> bool:
        current = today or _today_str()
        if self.water_date != current:
            if self.water_date and self.water_count_today > 0:
                self.water_history[self.water_date] = self.water_count_today
            self.water_date = current
            self.water_count_today = self.water_history.get(current, 0)
            self._prune_history()
            return True
        return False

    def recent_history(self, days: int = 7, today: Optional[str] = None) -> list[tuple[str, int]]:
        base_str = today or self.water_date or _today_str()
        try:
            end_date = datetime.date.fromisoformat(base_str)
        except ValueError:
            end_date = datetime.date.today()
        result: list[tuple[str, int]] = []
        for offset in range(days - 1, -1, -1):
            d_str = (end_date - datetime.timedelta(days=offset)).isoformat()
            cups = self.water_count_today if d_str == self.water_date else self.water_history.get(d_str, 0)
            result.append((d_str, cups))
        return result

    def current_streak(self, today: Optional[str] = None) -> int:
        base_str = today or self.water_date or _today_str()
        try:
            cursor = datetime.date.fromisoformat(base_str)
        except ValueError:
            cursor = datetime.date.today()
        goal = max(1, self.daily_water_goal)

        def cups_on(day: datetime.date) -> int:
            key = day.isoformat()
            return self.water_count_today if key == self.water_date else self.water_history.get(key, 0)

        if cups_on(cursor) < goal:
            cursor -= datetime.timedelta(days=1)
        streak = 0
        while streak < MAX_HISTORY_DAYS and cups_on(cursor) >= goal:
            streak += 1
            cursor -= datetime.timedelta(days=1)
        return streak

    def weekly_summary(self, today: Optional[str] = None) -> dict[str, float | int]:
        rows = self.recent_history(days=7, today=today)
        total = sum(c for _, c in rows)
        goal = max(1, self.daily_water_goal)
        days_hit = sum(1 for _, c in rows if c >= goal)
        return {
            "total_cups": total,
            "avg_cups": round(total / 7.0, 1),
            "days_hit_goal": days_hit,
            "streak": self.current_streak(today),
        }

    def export_history_csv(self, output_path: str) -> int:
        """Write merged hydration history to CSV. Returns number of rows written."""
        merged = dict(self.water_history)
        merged[self.water_date] = self.water_count_today
        goal = self.daily_water_goal
        with open(output_path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["date", "cups", "goal", "met_goal"])
            for d_str in sorted(merged.keys()):
                cups = merged[d_str]
                writer.writerow([d_str, cups, goal, "yes" if cups >= goal else "no"])
        return len(merged)

    def copy(self) -> "PetConfig":
        data = asdict(self)
        data["water_history"] = dict(self.water_history)
        return PetConfig(**data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PetConfig":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        cfg = cls(**known)
        cfg.sanitize()
        return cfg

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_config(path: Optional[str] = None, today: Optional[str] = None) -> PetConfig:
    cfg_path = path or default_config_path()
    try:
        with open(cfg_path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError("Config root must be a JSON object")
        cfg = PetConfig.from_dict(raw)
    except (OSError, ValueError, TypeError):
        cfg = PetConfig()
    cfg.roll_water_date(today)
    return cfg


def save_config(cfg: PetConfig, path: Optional[str] = None) -> bool:
    cfg.sanitize()
    cfg_path = path or default_config_path()
    directory = os.path.dirname(os.path.abspath(cfg_path))
    tmp_path = None
    try:
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".config_", suffix=".tmp", dir=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(cfg.to_dict(), fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_path, cfg_path)
        return True
    except OSError:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return False
