"""Subtle modern GTK3 CSS styling for Preferences and dialogs (light/dark safe)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk

PREFS_CSS = b"""
window.elephant-prefs notebook > header {
    border-bottom: 1px solid alpha(@theme_fg_color, 0.14);
}
window.elephant-prefs notebook > header tab {
    padding: 6px 12px;
    font-weight: 600;
}
window.elephant-prefs progressbar trough {
    min-height: 16px;
    border-radius: 8px;
    background-color: alpha(@theme_fg_color, 0.12);
}
window.elephant-prefs progressbar progress {
    min-height: 16px;
    border-radius: 8px;
    background-image: linear-gradient(to right, #2e9bf0, #34c77b);
}
window.elephant-prefs button {
    border-radius: 7px;
    padding: 5px 10px;
}
window.elephant-prefs .elephant-card {
    background-color: alpha(@theme_fg_color, 0.05);
    border: 1px solid alpha(@theme_fg_color, 0.10);
    border-radius: 10px;
    padding: 8px;
}
window.elephant-prefs entry,
window.elephant-prefs spinbutton {
    border-radius: 6px;
}
"""

_PROVIDER: Gtk.CssProvider | None = None


def apply_prefs_css(window: Gtk.Window) -> None:
    """Attach the v5.0 Preferences stylesheet once per process."""
    global _PROVIDER
    try:
        if _PROVIDER is None:
            provider = Gtk.CssProvider()
            provider.load_from_data(PREFS_CSS)
            screen = Gdk.Screen.get_default()
            if screen is not None:
                Gtk.StyleContext.add_provider_for_screen(
                    screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
                )
            _PROVIDER = provider
        window.get_style_context().add_class("elephant-prefs")
    except Exception:
        pass
