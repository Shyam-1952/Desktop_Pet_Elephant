"""XDG autostart desktop entry manager (also migrates legacy python3.desktop)."""

from __future__ import annotations

import os
import sys
from typing import Optional

from .constants import PROJECT_DIR

ENTRY_NAME = "desktop-pet-elephant.desktop"
LEGACY_ENTRY_NAME = "python3.desktop"


def default_autostart_dir() -> str:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = xdg if xdg else os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "autostart")


def _entry_path(autostart_dir: Optional[str] = None) -> str:
    return os.path.join(autostart_dir or default_autostart_dir(), ENTRY_NAME)


def _legacy_path(autostart_dir: Optional[str] = None) -> str:
    return os.path.join(autostart_dir or default_autostart_dir(), LEGACY_ENTRY_NAME)


def _legacy_references_pet(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        return "desktop_pet.py" in content
    except OSError:
        return False


def is_autostart_enabled(autostart_dir: Optional[str] = None) -> bool:
    base = autostart_dir or default_autostart_dir()
    primary = _entry_path(base)
    if os.path.isfile(primary):
        try:
            with open(primary, "r", encoding="utf-8") as fh:
                text = fh.read()
            if "X-GNOME-Autostart-enabled=false" in text:
                return False
            return True
        except OSError:
            return False
    legacy = _legacy_path(base)
    return os.path.isfile(legacy) and _legacy_references_pet(legacy)


def build_desktop_entry(script_path: Optional[str] = None, python_bin: Optional[str] = None) -> str:
    script = script_path or os.path.join(PROJECT_DIR, "desktop_pet.py")
    py = python_bin or sys.executable or "python3"
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Exec={py} {script}\n"
        "Hidden=false\n"
        "NoDisplay=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        "Name=Desktop Elephant\n"
        "Comment=Shaded 2D Desktop Baby Elephant pet and water reminder\n"
    )


def set_autostart(
    enabled: bool,
    autostart_dir: Optional[str] = None,
    script_path: Optional[str] = None,
) -> bool:
    base = autostart_dir or default_autostart_dir()
    primary = _entry_path(base)
    legacy = _legacy_path(base)
    try:
        # Remove legacy misnamed python3.desktop if it belongs to this pet
        if os.path.isfile(legacy) and _legacy_references_pet(legacy):
            os.unlink(legacy)

        if enabled:
            os.makedirs(base, exist_ok=True)
            with open(primary, "w", encoding="utf-8") as fh:
                fh.write(build_desktop_entry(script_path=script_path))
        else:
            if os.path.isfile(primary):
                os.unlink(primary)
        return True
    except OSError:
        return False
