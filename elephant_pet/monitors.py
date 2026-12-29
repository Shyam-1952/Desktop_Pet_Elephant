"""Multi-monitor bounds enumeration and selection helper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MonitorBounds:
    x: int
    y: int
    width: int
    height: int
    label: str = "Primary"


def list_monitors(display: Any) -> list[MonitorBounds]:
    """Return available monitor geometries from a Gdk.Display."""
    monitors: list[MonitorBounds] = []
    try:
        count = display.get_n_monitors()
    except Exception:
        return monitors
    for idx in range(count):
        mon = display.get_monitor(idx)
        if mon is None:
            continue
        geo = mon.get_geometry()
        model = mon.get_model() or f"Monitor {idx + 1}"
        monitors.append(
            MonitorBounds(
                x=int(geo.x),
                y=int(geo.y),
                width=int(geo.width),
                height=int(geo.height),
                label=f"Monitor {idx + 1} ({model}, {geo.width}\u00d7{geo.height})",
            )
        )
    return monitors


def resolve_bounds(display: Any, mode: str) -> MonitorBounds:
    """Resolve the active coordinate box for 'primary', 'all', or monitor index."""
    monitors = list_monitors(display)
    if not monitors:
        return MonitorBounds(0, 0, 1280, 720, "Default")

    if mode == "all" and len(monitors) > 1:
        min_x = min(m.x for m in monitors)
        min_y = min(m.y for m in monitors)
        max_x = max(m.x + m.width for m in monitors)
        max_y = max(m.y + m.height for m in monitors)
        return MonitorBounds(min_x, min_y, max_x - min_x, max_y - min_y, "All Monitors")

    if mode not in ("primary", "all"):
        try:
            idx = int(mode)
            if 0 <= idx < len(monitors):
                return monitors[idx]
        except ValueError:
            pass

    primary = display.get_primary_monitor()
    if primary is not None:
        geo = primary.get_geometry()
        return MonitorBounds(int(geo.x), int(geo.y), int(geo.width), int(geo.height), "Primary")
    return monitors[0]
