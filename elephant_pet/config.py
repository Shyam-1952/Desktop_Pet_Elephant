"""Persistent JSON configuration, themes, quiet hours, and 30-day hydration history."""

from __future__ import annotations

import datetime
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from .constants import VALID_OUTFITS, VALID_THEMES

MAX_HISTORY_DAYS = 30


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


def is_in_quiet_hours(hour: int, start_hour: int, end_hour: int) -> bool:
    """Return True if hour (0..23) falls inside [start_hour, end_hour)."""
    h = hour % 24
    s = start_hour % 24
    e = end_hour % 24
    if s == e:
        return False
    if s < e:
        return s <= h < e
    return h >= s or h < e


@dataclass
class PetConfig:
    """Validated user preferences and hydration progress."""

    # Appearance & movement
    draw_scale: float = 2.0
    walk_speed: float = 0.65
    theme: str = "classic"
    outfit: str = "auto"
    remember_position: bool = True
    last_x: Optional[int] = None
    last_y: Optional[int] = None
    monitor_mode: str = "primary"  # "primary", "all", or monitor index string "0", "1", ...

    # Audio
    sounds_enabled: bool = True
    volume: int = 75

    # Screenshot helper
    auto_hide_on_printscreen: bool = True

    # Water & break reminders
    reminders_enabled: bool = True
    reminder_interval_min: int = 30
    reminder_snooze_min: int = 5
    daily_water_goal: int = 8
    break_reminders_enabled: bool = False
    break_interval_min: int = 45
    quiet_hours_enabled: bool = False
    quiet_start_hour: int = 22
    quiet_end_hour: int = 8

    # Hydration stats & history (date ISO -> cups)
    water_count_today: int = 0
    water_date: str = ""
    water_history: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.sanitize()

    def sanitize(self) -> None:
        self.draw_scale = round(_clamp(self.draw_scale, 1.0, 3.0, 2.0), 2)
        self.walk_speed = round(_clamp(self.walk_speed, 0.25, 2.5, 0.65), 2)
        if self.theme not in VALID_THEMES:
            self.theme = "classic"
        if self.outfit not in VALID_OUTFITS:
            self.outfit = "auto"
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

        self.sounds_enabled = _as_bool(self.sounds_enabled, True)
        self.volume = _clamp_int(self.volume, 0, 100, 75)
        self.auto_hide_on_printscreen = _as_bool(self.auto_hide_on_printscreen, True)

        self.reminders_enabled = _as_bool(self.reminders_enabled, True)
        self.reminder_interval_min = _clamp_int(self.reminder_interval_min, 5, 180, 30)
        self.reminder_snooze_min = _clamp_int(self.reminder_snooze_min, 1, 60, 5)
        self.daily_water_goal = _clamp_int(self.daily_water_goal, 1, 24, 8)

        self.break_reminders_enabled = _as_bool(self.break_reminders_enabled, False)
        self.break_interval_min = _clamp_int(self.break_interval_min, 10, 180, 45)
        self.quiet_hours_enabled = _as_bool(self.quiet_hours_enabled, False)
        self.quiet_start_hour = _clamp_int(self.quiet_start_hour, 0, 23, 22)
        self.quiet_end_hour = _clamp_int(self.quiet_end_hour, 0, 23, 8)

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

    def _prune_history(self) -> None:
        if len(self.water_history) <= MAX_HISTORY_DAYS:
            return
        keep_keys = sorted(self.water_history.keys())[-MAX_HISTORY_DAYS:]
        self.water_history = {k: self.water_history[k] for k in keep_keys}

    def sync_today_history(self) -> None:
        self.water_history[self.water_date] = self.water_count_today
        self._prune_history()

    def roll_water_date(self, today: Optional[str] = None) -> bool:
        """Archive previous day count into water_history and reset if date changed."""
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
        """Return oldest-to-newest list of (ISO date, cup count) for the last N days."""
        base_str = today or self.water_date or _today_str()
        try:
            end_date = datetime.date.fromisoformat(base_str)
        except ValueError:
            end_date = datetime.date.today()
        result: list[tuple[str, int]] = []
        for offset in range(days - 1, -1, -1):
            d_str = (end_date - datetime.timedelta(days=offset)).isoformat()
            if d_str == self.water_date:
                result.append((d_str, self.water_count_today))
            else:
                result.append((d_str, self.water_history.get(d_str, 0)))
        return result

    def current_streak(self, today: Optional[str] = None) -> int:
        """Count consecutive days meeting daily_water_goal (counting today or up to yesterday)."""
        base_str = today or self.water_date or _today_str()
        try:
            cursor = datetime.date.fromisoformat(base_str)
        except ValueError:
            cursor = datetime.date.today()

        goal = max(1, self.daily_water_goal)

        def cups_on(day: datetime.date) -> int:
            key = day.isoformat()
            if key == self.water_date:
                return self.water_count_today
            return self.water_history.get(key, 0)

        # If today hasn't reached the goal yet, allow streak ending yesterday
        if cups_on(cursor) < goal:
            cursor -= datetime.timedelta(days=1)

        streak = 0
        while streak < MAX_HISTORY_DAYS and cups_on(cursor) >= goal:
            streak += 1
            cursor -= datetime.timedelta(days=1)
        return streak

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
