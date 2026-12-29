"""Optional Wayland layer-shell integration (graceful fallback when unavailable)."""

from __future__ import annotations

from typing import Any

import gi

_LAYER_SHELL = None
try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell as _LAYER_SHELL  # type: ignore[no-redef]
except (ValueError, ImportError):
    _LAYER_SHELL = None


def layer_shell_available() -> bool:
    return _LAYER_SHELL is not None


def configure_layer_shell(window: Any) -> bool:
    """Attach GtkLayerShell overlay hints on Wayland if installed."""
    if _LAYER_SHELL is None:
        return False
    try:
        if not _LAYER_SHELL.is_supported():
            return False
        _LAYER_SHELL.init_for_window(window)
        _LAYER_SHELL.set_layer(window, _LAYER_SHELL.Layer.OVERLAY)
        _LAYER_SHELL.set_keyboard_mode(window, _LAYER_SHELL.KeyboardMode.NONE)
        _LAYER_SHELL.set_exclusive_zone(window, -1)
        _LAYER_SHELL.set_anchor(window, _LAYER_SHELL.Edge.BOTTOM, True)
        _LAYER_SHELL.set_anchor(window, _LAYER_SHELL.Edge.RIGHT, True)
        return True
    except Exception:
        return False
