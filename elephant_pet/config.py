"""Persistent JSON configuration and daily hydration tracking."""

from __future__ import annotations

import datetime
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from typing import Any, Optional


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
    if num != num:  # NaN guard
        return fallback
    return max(lo, min(hi, num))


def _clamp_int(value: Any, lo: int, hi: int, fallback: int) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return fallback
    return max(lo, min(hi, num))


def _as_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    return fallback


@dataclass
class PetConfig:
    """Validated user preferences and hydration progress."""

    # Appearance & movement
    draw_scale: float = 2.0
    walk_speed: float = 0.65
    remember_position: bool = True
    last_x: Optional[int] = None
    last_y: Optional[int] = None

    # Audio
    sounds_enabled: bool = True
    volume: int = 75  # 0..100

    # Screenshot helper
    auto_hide_on_printscreen: bool = True

    # Water reminders
    reminders_enabled: bool = True
    reminder_interval_min: int = 30
    reminder_snooze_min: int = 5
    daily_water_goal: int = 8

    # Hydration stats
    water_count_today: int = 0
    water_date: str = ""

    def __post_init__(self) -> None:
        self.sanitize()

    def sanitize(self) -> None:
        self.draw_scale = round(_clamp(self.draw_scale, 1.0, 3.0, 2.0), 2)
        self.walk_speed = round(_clamp(self.walk_speed, 0.25, 2.5, 0.65), 2)
        self.remember_position = _as_bool(self.remember_position, True)

        if self.last_x is not None:
            try:
                self.last_x = int(self.last_x)
            except (TypeError, ValueError):
                self.last_x = None
        if self.last_y is not None:
            try:
                self.last_y = int(self.last_y)
            except (TypeError, ValueError):
                self.last_y = None

        self.sounds_enabled = _as_bool(self.sounds_enabled, True)
        self.volume = _clamp_int(self.volume, 0, 100, 75)
        self.auto_hide_on_printscreen = _as_bool(self.auto_hide_on_printscreen, True)

        self.reminders_enabled = _as_bool(self.reminders_enabled, True)
        self.reminder_interval_min = _clamp_int(self.reminder_interval_min, 5, 180, 30)
        self.reminder_snooze_min = _clamp_int(self.reminder_snooze_min, 1, 60, 5)
        self.daily_water_goal = _clamp_int(self.daily_water_goal, 1, 24, 8)

        self.water_count_today = _clamp_int(self.water_count_today, 0, 200, 0)
        if not isinstance(self.water_date, str) or not self.water_date:
            self.water_date = _today_str()

    def roll_water_date(self, today: Optional[str] = None) -> bool:
        """Reset daily water count if the calendar date changed."""
        current = today or _today_str()
        if self.water_date != current:
            self.water_date = current
            self.water_count_today = 0
            return True
        return False

    def copy(self) -> "PetConfig":
        return PetConfig(**asdict(self))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PetConfig":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        cfg = cls(**known)
        cfg.sanitize()
        return cfg

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_config(path: Optional[str] = None, today: Optional[str] = None) -> PetConfig:
    """Load config from disk, returning safe defaults on missing/corrupt files."""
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
    """Atomically write config JSON to disk."""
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
