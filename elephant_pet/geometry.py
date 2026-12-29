"""Single source of truth for pet geometry, hitboxes, transforms, and scaling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .constants import (
    EDGE_MARGIN,
    INTERACTION_BODY,
    INTERACTION_EAR,
    INTERACTION_FOOT,
    INTERACTION_HEAD,
    INTERACTION_TAIL,
    INTERACTION_TRUNK,
)

# All local coordinates are defined for an unscaled elephant facing RIGHT (direction >= 0).
# Origin (0, 0) is near the center-top of the torso.
BASE_WIN_W = 140.0
BASE_WIN_H = 128.0
BASE_ORIGIN_X = 70.0
BASE_ORIGIN_Y = 70.0  # Leaves generous headroom for speech / inline reminder bubbles

# Visible elephant bounds in local coordinates (used for edge patrol waypoints)
LOCAL_LEFT = -44.0
LOCAL_RIGHT = 46.0
LOCAL_TOP = -34.0
LOCAL_BOTTOM = 49.0


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.x + self.w and self.y <= py <= self.y + self.h

    def to_int_tuple(self) -> tuple[int, int, int, int]:
        return (int(round(self.x)), int(round(self.y)), int(round(self.w)), int(round(self.h)))


# Ordered click hitboxes in unscaled local coordinates (checked top-to-bottom).
LOCAL_HITBOXES: tuple[tuple[str, Rect], ...] = (
    (INTERACTION_TAIL, Rect(-46.0, 8.0, 20.0, 34.0)),
    (INTERACTION_FOOT, Rect(-26.0, 36.0, 54.0, 14.0)),
    (INTERACTION_TRUNK, Rect(24.0, -8.0, 26.0, 54.0)),
    (INTERACTION_EAR, Rect(-26.0, -34.0, 34.0, 48.0)),
    (INTERACTION_HEAD, Rect(0.0, -34.0, 38.0, 46.0)),
    (INTERACTION_BODY, Rect(-40.0, 0.0, 72.0, 48.0)),
)

# Window-space input-shape parts (derived directly from local geometry).
LOCAL_INPUT_PARTS: tuple[Rect, ...] = (
    Rect(-38.0, 0.0, 72.0, 34.0),    # Main body
    Rect(-4.0, -34.0, 44.0, 42.0),   # Head
    Rect(-26.0, -34.0, 38.0, 44.0),  # Ear
    Rect(24.0, -14.0, 24.0, 54.0),   # Trunk
    Rect(-30.0, 30.0, 64.0, 22.0),   # Feet
    Rect(-47.0, 8.0, 22.0, 36.0),    # Tail
)

# Action-bubble clearance rectangle (covers raised trunk / bubbles when active)
LOCAL_BUBBLE_ZONE = Rect(-64.0, -68.0, 128.0, 40.0)


@dataclass(frozen=True)
class PetGeometry:
    """Scaled window dimensions and coordinate transforms."""

    scale: float = 2.0

    @property
    def win_w(self) -> int:
        return int(round(BASE_WIN_W * self.scale))

    @property
    def win_h(self) -> int:
        return int(round(BASE_WIN_H * self.scale))

    @property
    def origin_x(self) -> float:
        return BASE_ORIGIN_X * self.scale

    @property
    def origin_y(self) -> float:
        return BASE_ORIGIN_Y * self.scale

    def local_to_window(self, lx: float, ly: float, direction: int) -> tuple[float, float]:
        signed_x = -lx if direction < 0 else lx
        return (self.origin_x + signed_x * self.scale, self.origin_y + ly * self.scale)

    def window_to_local(self, wx: float, wy: float, direction: int) -> tuple[float, float]:
        dx = (wx - self.origin_x) / self.scale
        lx = -dx if direction < 0 else dx
        ly = (wy - self.origin_y) / self.scale
        return (lx, ly)

    def local_rect_to_window(self, rect: Rect, direction: int) -> Rect:
        x1, y1 = self.local_to_window(rect.x, rect.y, direction)
        x2, y2 = self.local_to_window(rect.x + rect.w, rect.y + rect.h, direction)
        return Rect(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))

    def hit_test_part(self, wx: float, wy: float, direction: int) -> Optional[str]:
        """Return the clicked body-part interaction name, or None if outside."""
        lx, ly = self.window_to_local(wx, wy, direction)
        for part, rect in LOCAL_HITBOXES:
            if rect.contains(lx, ly):
                return part
        return None

    def input_shape_rects(
        self,
        direction: int,
        include_bubble_zone: bool = False,
        extra_rects: tuple[Rect, ...] = (),
    ) -> list[tuple[int, int, int, int]]:
        """Return window-space integer rectangles for X11 input_shape_combine_region."""
        rects = [
            self.local_rect_to_window(r, direction).to_int_tuple()
            for r in LOCAL_INPUT_PARTS
        ]
        if include_bubble_zone:
            rects.append(self.local_rect_to_window(LOCAL_BUBBLE_ZONE, 1).to_int_tuple())
        for r in extra_rects:
            rects.append(r.to_int_tuple())
        return rects

    def compute_waypoints(
        self,
        screen_w: int,
        screen_h: int,
        margin: int = EDGE_MARGIN,
    ) -> list[tuple[float, float]]:
        """Return screen-edge patrol corners starting at bottom-right (Home)."""
        left_x = margin - (self.origin_x + LOCAL_LEFT * self.scale)
        right_x = screen_w - (self.origin_x + LOCAL_RIGHT * self.scale) - margin
        top_y = margin - (self.origin_y + LOCAL_TOP * self.scale)
        bottom_y = screen_h - (self.origin_y + LOCAL_BOTTOM * self.scale) - margin

        return [
            (right_x, bottom_y),  # 0: Home (bottom-right)
            (left_x, bottom_y),   # 1: Bottom-left
            (left_x, top_y),      # 2: Top-left
            (right_x, top_y),     # 3: Top-right
        ]

    def clamp_to_screen(
        self,
        x: float,
        y: float,
        screen_w: int,
        screen_h: int,
    ) -> tuple[float, float]:
        """Keep the visible elephant inside the monitor bounds."""
        min_x = -(self.origin_x + LOCAL_LEFT * self.scale)
        max_x = screen_w - (self.origin_x + LOCAL_RIGHT * self.scale)
        min_y = -(self.origin_y + LOCAL_TOP * self.scale)
        max_y = screen_h - (self.origin_y + LOCAL_BOTTOM * self.scale)
        return (max(min_x, min(max_x, x)), max(min_y, min(max_y, y)))
