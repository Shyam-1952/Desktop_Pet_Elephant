"""Optional system tray indicator (AyatanaAppIndicator3 / AppIndicator3)."""

from __future__ import annotations

import os
from typing import Callable, Optional

import gi

from .constants import ASSET_DIR

_INDICATOR_MOD = None
for _ns in ("AyatanaAppIndicator3", "AppIndicator3"):
    try:
        gi.require_version(_ns, "0.1")
        _INDICATOR_MOD = __import__(f"gi.repository.{_ns}", fromlist=[_ns])
        break
    except (ValueError, ImportError):
        continue

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk


class TrayIndicator:
    """Shows a compact tray menu when AyatanaAppIndicator3/AppIndicator3 is installed."""

    def __init__(
        self,
        on_toggle_visible: Callable[[], None],
        on_log_water: Callable[[], None],
        on_toggle_focus: Callable[[], None],
        on_toggle_mute: Callable[[], None],
        on_open_prefs: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._indicator = None
        self._water_item: Optional[Gtk.MenuItem] = None
        self._mute_item: Optional[Gtk.MenuItem] = None
        self._focus_item: Optional[Gtk.MenuItem] = None
        self._visible_item: Optional[Gtk.MenuItem] = None

        if _INDICATOR_MOD is None:
            return

        try:
            ind = _INDICATOR_MOD.Indicator.new(
                "desktop-pet-elephant",
                "face-smile",
                _INDICATOR_MOD.IndicatorCategory.APPLICATION_STATUS,
            )
            icon_path = os.path.join(ASSET_DIR, "tray_icon.png")
            if os.path.isfile(icon_path):
                try:
                    ind.set_icon_full(icon_path, "Desktop Elephant")
                except Exception:
                    pass
            ind.set_status(_INDICATOR_MOD.IndicatorStatus.ACTIVE)

            menu = Gtk.Menu()

            self._visible_item = Gtk.MenuItem(label="Hide Elephant")
            self._visible_item.connect("activate", lambda _w: on_toggle_visible())
            menu.append(self._visible_item)

            self._water_item = Gtk.MenuItem(label="Log Water Cup")
            self._water_item.connect("activate", lambda _w: on_log_water())
            menu.append(self._water_item)

            self._focus_item = Gtk.MenuItem(label="Start Focus (25 min)")
            self._focus_item.connect("activate", lambda _w: on_toggle_focus())
            menu.append(self._focus_item)

            self._mute_item = Gtk.MenuItem(label="Mute Sounds")
            self._mute_item.connect("activate", lambda _w: on_toggle_mute())
            menu.append(self._mute_item)

            menu.append(Gtk.SeparatorMenuItem())

            prefs_item = Gtk.MenuItem(label="Preferences\u2026")
            prefs_item.connect("activate", lambda _w: on_open_prefs())
            menu.append(prefs_item)

            quit_item = Gtk.MenuItem(label="Quit")
            quit_item.connect("activate", lambda _w: on_quit())
            menu.append(quit_item)

            menu.show_all()
            ind.set_menu(menu)
            self._indicator = ind
        except Exception:
            self._indicator = None

    @property
    def available(self) -> bool:
        return self._indicator is not None

    def update(
        self,
        visible: bool,
        water_label: str,
        muted: bool,
        focusing: bool,
        focus_label: str = "",
    ) -> None:
        if not self.available:
            return
        if self._visible_item is not None:
            self._visible_item.set_label("Hide Elephant" if visible else "Show Elephant")
        if self._water_item is not None:
            self._water_item.set_label(f"Log Cup ({water_label})")
        if self._mute_item is not None:
            self._mute_item.set_label("Unmute Sounds" if muted else "Mute Sounds")
        if self._focus_item is not None:
            self._focus_item.set_label(
                f"Stop Focus ({focus_label})" if focusing else "Start Focus (25 min)"
            )
