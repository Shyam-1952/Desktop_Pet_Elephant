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
BASE_WIN_W = 140.0
BASE_WIN_H = 168.0
BASE_ORIGIN_X = 70.0
BASE_ORIGIN_Y = 70.0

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

LOCAL_BUBBLE_ZONE = Rect(-66.0, -68.0, 132.0, 42.0)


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
        bottom_margin: Optional[int] = None,
        screen_x: int = 0,
        screen_y: int = 0,
    ) -> list[tuple[float, float]]:
        """Return screen-edge patrol corners starting at bottom-right (Home)."""
        bm = margin if bottom_margin is None else bottom_margin
        left_x = screen_x + margin - (self.origin_x + LOCAL_LEFT * self.scale)
        right_x = screen_x + screen_w - (self.origin_x + LOCAL_RIGHT * self.scale) - margin
        top_y = screen_y + margin - (self.origin_y + LOCAL_TOP * self.scale)
        bottom_y = screen_y + screen_h - (self.origin_y + LOCAL_BOTTOM * self.scale) - bm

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
        screen_x: int = 0,
        screen_y: int = 0,
        bottom_margin: int = 0,
        edge_margin: int = 0,
    ) -> tuple[float, float]:
        min_x = screen_x + edge_margin - (self.origin_x + LOCAL_LEFT * self.scale)
        max_x = screen_x + screen_w - (self.origin_x + LOCAL_RIGHT * self.scale) - edge_margin
        min_y = screen_y + edge_margin - (self.origin_y + LOCAL_TOP * self.scale)
        max_y = screen_y + screen_h - (self.origin_y + LOCAL_BOTTOM * self.scale) - bottom_margin
        return (max(min_x, min(max_x, x)), max(min_y, min(max_y, y)))

    def snap_to_screen_edges(
        self,
        x: float,
        y: float,
        screen_w: int,
        screen_h: int,
        screen_x: int = 0,
        screen_y: int = 0,
        edge_margin: int = 0,
        bottom_margin: int = 0,
        threshold: float = 18.0,
        force_nearest: bool = False,
    ) -> tuple[float, float]:
        """Snap pet to screen edges / dock line (optionally always docking to nearest edge)."""
        min_x = screen_x + edge_margin - (self.origin_x + LOCAL_LEFT * self.scale)
        max_x = screen_x + screen_w - (self.origin_x + LOCAL_RIGHT * self.scale) - edge_margin
        min_y = screen_y + edge_margin - (self.origin_y + LOCAL_TOP * self.scale)
        max_y = screen_y + screen_h - (self.origin_y + LOCAL_BOTTOM * self.scale) - bottom_margin
        sx = max(min_x, min(max_x, x))
        sy = max(min_y, min(max_y, y))
        snapped_x = False
        snapped_y = False
        if abs(sx - min_x) <= threshold:
            sx = min_x
            snapped_x = True
        elif abs(sx - max_x) <= threshold:
            sx = max_x
            snapped_x = True
        if abs(sy - min_y) <= threshold:
            sy = min_y
            snapped_y = True
        elif abs(sy - max_y) <= threshold:
            sy = max_y
            snapped_y = True
        if force_nearest and not snapped_x and not snapped_y:
            nearest = min(
                (abs(sx - min_x), "x", min_x),
                (abs(max_x - sx), "x", max_x),
                (abs(sy - min_y), "y", min_y),
                (abs(max_y - sy), "y", max_y),
                key=lambda item: item[0],
            )
            if nearest[1] == "x":
                sx = nearest[2]
            else:
                sy = nearest[2]
        return (sx, sy)
