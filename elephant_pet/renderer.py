"""Upgraded sculpted-2D Cairo vector renderer with themes, outfits, toys, and focus HUD."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass

import cairo

from .constants import (
    ASSET_DIR,
    EAR_IDLE_FLAP,
    EAR_WALK_FLAP,
    EYE_DARK,
    FOOD_BOUNCE_AMOUNT,
    FOOD_VISIBLE_TICKS,
    GESTURE_ICONS,
    HAPPY_BOUNCE_AMOUNT,
    HEART_TICKS,
    MOOD_HAPPY,
    MOOD_SLEEPY,
    MOUTH_COLOR,
    SIT_BODY_DROP,
    SIT_HEAD_DROP,
    SLEEP_BREATH_AMOUNT,
    SLEEP_BREATH_SPEED,
    SPARKLE_TICKS,
    STATE_SIT,
    STATE_SLEEP,
    STATE_STAND,
    STATE_WALK,
    SURPRISE_BOUNCE_AMOUNT,
    TAIL_WALK_SWING,
    TIME_DAY,
    TIME_EVENING,
    TIME_MORNING,
    TIME_NIGHT,
    TOENAIL,
    TRUNK_IDLE_SWING,
    TRUNK_WALK_SWING,
    TUSK,
    ThemePalette,
    WALK_BODY_BOB,
    get_theme,
)
from .geometry import Rect
from .reminders import WaterReminderController
from .state import PetState


@dataclass
class ReminderBubbleLayout:
    bubble_rect: Rect
    yes_rect: Rect
    snooze_rect: Rect
    placed_below: bool = False


@dataclass
class QuickBarLayout:
    bar_rect: Rect
    buttons: dict[str, Rect]


@dataclass
class ActionPillLayout:
    pill_rect: Rect
    button_rect: Rect


QUICK_BAR_ACTIONS = ("feed", "fetch", "water", "focus", "sleep", "prefs")
TOUR_MESSAGES = (
    "Hi! Drag me anywhere on screen.",
    "Right-click me for toys & Focus.",
    "Hover for tools. F9 hides me!",
)


def _rounded_rect_path(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    cr.new_path()
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.arc(x + w - r, y + r, r, 1.5 * math.pi, 2.0 * math.pi)
    cr.arc(x + w - r, y + h - r, r, 0.0, 0.5 * math.pi)
    cr.arc(x + r, y + h - r, r, 0.5 * math.pi, math.pi)
    cr.close_path()


def _shaded_fill(
    cr: cairo.Context,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    light: tuple[float, float, float],
    base: tuple[float, float, float],
    dark: tuple[float, float, float],
    light_offset: tuple[float, float] = (-0.32, -0.38),
) -> None:
    lx = cx + light_offset[0] * rx
    ly = cy + light_offset[1] * ry
    grad = cairo.RadialGradient(lx, ly, 0, cx, cy, max(rx, ry) * 1.45)
    grad.add_color_stop_rgb(0.0, *light)
    grad.add_color_stop_rgb(0.55, *base)
    grad.add_color_stop_rgb(1.0, *dark)
    cr.set_source(grad)


def _draw_shaded_ellipse(
    cr: cairo.Context,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    light: tuple[float, float, float],
    base: tuple[float, float, float],
    dark: tuple[float, float, float],
    light_offset: tuple[float, float] = (-0.32, -0.38),
    contour: tuple[float, float, float] | None = None,
) -> None:
    _shaded_fill(cr, cx, cy, rx, ry, light, base, dark, light_offset)
    cr.save()
    cr.translate(cx, cy)
    cr.scale(rx, ry)
    cr.new_path()
    cr.arc(0, 0, 1, 0, 2 * math.pi)
    cr.restore()
    if contour is not None:
        cr.fill_preserve()
        cr.set_source_rgba(contour[0], contour[1], contour[2], 0.30)
        cr.set_line_width(0.8)
        cr.stroke()
    else:
        cr.fill()


def _draw_tapered_trunk(
    cr: cairo.Context,
    pal: ThemePalette,
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    segments: int = 20,
    base_r: float = 7.0,
    tip_r: float = 3.0,
) -> None:
    pts: list[tuple[float, float, float]] = []
    for i in range(segments + 1):
        t = i / segments
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        r = base_r + (tip_r - base_r) * t
        _draw_shaded_ellipse(cr, x, y, r, r, pal.skin_light, pal.skin, pal.skin_dark)
        pts.append((x, y, r))

    cr.save()
    cr.set_source_rgba(pal.skin_deep[0], pal.skin_deep[1], pal.skin_deep[2], 0.24)
    cr.set_line_width(0.85)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    for idx in (5, 9, 13):
        if idx + 1 >= len(pts):
            continue
        x, y, r = pts[idx]
        nx, ny, _ = pts[idx + 1]
        tx, ty = nx - x, ny - y
        length = math.hypot(tx, ty) or 1.0
        px, py = -ty / length, tx / length
        span = r * 0.55
        cr.new_path()
        cr.move_to(x - px * span, y - py * span)
        cr.line_to(x + px * span, y + py * span)
        cr.stroke()
    cr.restore()

    tx, ty, tr = pts[-1]
    cr.save()
    cr.set_source_rgba(pal.skin_deep[0], pal.skin_deep[1], pal.skin_deep[2], 0.35)
    cr.new_path()
    cr.arc(tx + 0.5, ty + 0.2, max(1.0, tr * 0.48), 0, 2 * math.pi)
    cr.fill()
    cr.restore()


# Per-pose normalized metrics so the baby elephant's body, head & garland stay
# identical in scale and rock-solid horizontally across every animation frame.
# Tuple: (target_local_height, garland_nx, sole_ratio)
PHOTO_POSE_METRICS: dict[str, tuple[float, float, float]] = {
    "stand":       (80.0, 0.326, 0.9870),
    "blink":       (79.0, 0.323, 0.9959),
    "sit":         (81.5, 0.349, 0.9938),
    "sleep":       (62.5, 0.321, 0.9947),
    "happy":       (89.5, 0.350, 0.9947),
    "play":        (78.5, 0.376, 0.9952),
    # Multi-angle 2.5D/3D companion sprites (exact measured dimensions & baselines)
    "front":       (82.0, 0.493, 0.9953),
    "front_blink": (82.0, 0.493, 0.9953),
    "front_happy": (90.0, 0.493, 0.9953),
    "front_sit":   (80.0, 0.493, 0.9953),
    "quarter":     (82.0, 0.397, 0.9938),
    "back":        (80.0, 0.486, 0.9953),
    "eat":         (80.0, 0.350, 0.9940),
}
PHOTO_GARLAND_ANCHOR_X = -16.6  # Left-facing local x of stand.png's garland center


class ElephantRenderer:
    """Renders PetState onto a Cairo context with themes, outfits, toys, and UI."""

    def __init__(self) -> None:
        self.last_reminder_layout: ReminderBubbleLayout | None = None
        self.last_quick_bar_layout: QuickBarLayout | None = None
        self.last_undo_layout: ActionPillLayout | None = None
        self.last_tour_layout: ActionPillLayout | None = None
        self.last_focus_pill_rect: Rect | None = None
        self.hovered_focus_pill: bool = False
        self._photo_cache: dict[str, cairo.ImageSurface | None] = {}
        self._rig_loaded: bool = False
        self._rig_meta: dict | None = None
        self._rig_surfaces: dict[str, cairo.ImageSurface] = {}

    def _ensure_photo_rig(self) -> bool:
        """Lazy-load articulated leg rig slices from assets/rig/ once per renderer."""
        if self._rig_loaded:
            return self._rig_meta is not None
        self._rig_loaded = True
        rig_dir = os.path.join(ASSET_DIR, "rig")
        meta_path = os.path.join(rig_dir, "rig_meta.json")
        if not os.path.isfile(meta_path):
            return False
        try:
            with open(meta_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            required = ("body", "tail")
            names = list(required) + [
                f"{leg}_{seg}"
                for leg in ("fr", "fl", "br", "bl")
                for seg in ("upper", "lower", "full")
            ]
            loaded: dict[str, cairo.ImageSurface] = {}
            for name in names:
                p = os.path.join(rig_dir, f"{name}.png")
                if not os.path.isfile(p):
                    return False
                loaded[name] = cairo.ImageSurface.create_from_png(p)
            eye_p = os.path.join(rig_dir, "eye_blink.png")
            if os.path.isfile(eye_p):
                loaded["eye_blink"] = cairo.ImageSurface.create_from_png(eye_p)
            for opt in ("body_idle", "trunk"):
                op = os.path.join(rig_dir, f"{opt}.png")
                if os.path.isfile(op):
                    loaded[opt] = cairo.ImageSurface.create_from_png(op)
            self._rig_meta = meta
            self._rig_surfaces = loaded
            return True
        except Exception:
            self._rig_meta = None
            self._rig_surfaces = {}
            return False

    @staticmethod
    def _elephant_leg_kinematics(
        phi: float,
        offset: float,
        max_swing_deg: float,
        max_lift_px: float,
        max_knee_deg: float,
        stance_frac: float = 0.58,
    ) -> tuple[float, float, float]:
        """Lateral-sequence single-foot elephant leg kinematics in left-facing sprite space."""
        u = ((phi - offset) % (2.0 * math.pi)) / (2.0 * math.pi)
        if u < stance_frac:
            # Planted stance: constant angular sweep forward (+max) -> backward (-max)
            t = u / stance_frac
            ang = max_swing_deg * (1.0 - 2.0 * t)
            return (ang, 0.0, 0.0)
        # Swing: peel foot off ground, bend slightly at knee, arc forward
        s = (u - stance_frac) / (1.0 - stance_frac)
        e = 0.5 - 0.5 * math.cos(math.pi * s)
        ang = -max_swing_deg + 2.0 * max_swing_deg * e
        lift = -max_lift_px * math.sin(math.pi * s)
        knee = -max_knee_deg * math.sin(math.pi * s)
        return (ang, lift, knee)

    def _paint_rig_surface(self, cr: cairo.Context, surf: cairo.ImageSurface) -> None:
        pat = cairo.SurfacePattern(surf)
        pat.set_filter(cairo.FILTER_GOOD)
        cr.set_source(pat)
        cr.paint()

    def _draw_photo_rig_walk(
        self,
        cr: cairo.Context,
        pet: PetState,
        facing: float,
    ) -> None:
        """Render the articulated photorealistic elephant rig for walking & living idle."""
        assert self._rig_meta is not None
        img_w, img_h = self._rig_meta["canvas"]
        pivots = self._rig_meta["pivots"]

        target_h, garland_nx, sole_ratio = PHOTO_POSE_METRICS["stand"]
        target_w = target_h * (img_w / img_h)
        sc_x = target_w / img_w
        sc_y = target_h / img_h
        draw_x = PHOTO_GARLAND_ANCHOR_X - garland_nx * target_w
        draw_y = -target_h * sole_ratio

        phi = pet.leg_phase
        # Smooth walk blend: 0.0 = calm living stand, 1.0 = full lateral-sequence stride
        wb = max(0.0, min(1.0, pet.walk_blend if pet.state == STATE_WALK or pet.walk_blend > 0.015 else 0.0))
        if pet.state == STATE_WALK and wb < 0.05:
            wb = 1.0  # Direct headless renders that set pet.state = STATE_WALK without ticking

        # Living body motion: heave when walking, soft slow ribcage breath when standing
        breath = math.sin(pet.frame * 0.052) * 3.8
        stretch_k = math.sin((pet.wake_stretch_ticks / 32.0) * math.pi) if pet.wake_stretch_ticks > 0 else 0.0
        body_dy = (
            wb * (-4.2 * abs(math.sin(phi * 2.0)))
            + (1.0 - wb) * (-breath * 0.5)
            - stretch_k * 10.0
        )
        hover_lean = math.radians(pet.hover_x * 1.1) if (pet.pointer_hovering and wb < 0.2) else 0.0
        body_rot = wb * math.radians(0.50 * math.sin(phi * 2.0 + 0.4)) + hover_lean + math.radians(stretch_k * -2.2)
        tail_rot = (
            math.radians((4.2 * wb + 2.4 * (1.0 - wb)) * math.sin(phi * wb + pet.frame * 0.045 * (1.0 - wb) + 0.8))
        )
        # Subtle living trunk sway (gentle pendulum synced with stride or calm breathing)
        trunk_rot = math.radians(
            wb * 3.0 * math.sin(phi + 0.5) + (1.0 - wb) * 2.3 * math.sin(pet.frame * 0.038)
        )
        use_live_trunk = "body_idle" in self._rig_surfaces and "trunk" in self._rig_surfaces and "trunk" in pivots

        leg_specs = (
            ("fr", 1.5 * math.pi, 11.0, 22.0, 17.5),
            ("br", 1.0 * math.pi, 10.5, 19.0, 13.5),
            ("fl", 0.5 * math.pi, 11.0, 22.0, 17.5),
            ("bl", 0.0 * math.pi, 10.5, 19.0, 13.5),
        )
        kin: dict[str, tuple[float, float, float]] = {}
        for name, offset, swing_d, lift_px, knee_d in leg_specs:
            if wb <= 0.001:
                kin[name] = (0.0, 0.0, 0.0)
            else:
                a, l, k = self._elephant_leg_kinematics(phi, offset, swing_d, lift_px, knee_d)
                kin[name] = (a * wb, l * wb, k * wb)

        def draw_foot_shadow(name: str) -> None:
            info = pivots[name]
            px, py = info["pivot"]
            sole_y = info["sole_y"]
            ang_d, lift, _ = kin[name]
            rad = math.radians(ang_d)
            l_len = sole_y - py
            fx = px - l_len * math.sin(rad)
            # Lift fades and shrinks the foot's contact shadow smoothly
            lift_frac = max(0.0, min(1.0, -lift / 24.0))
            r_x = (42.0 if name in ("fl", "fr") else 38.0) * (1.0 - lift_frac * 0.32)
            alpha = (0.28 if name in ("fl", "bl") else 0.20) * (1.0 - lift_frac * 0.58)
            cr.save()
            cr.translate(fx, sole_y + 2.0)
            cr.scale(1.0, 0.24)
            grad = cairo.RadialGradient(0, 0, 2, 0, 0, r_x)
            grad.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, alpha)
            grad.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
            cr.set_source(grad)
            cr.new_path()
            cr.arc(0, 0, r_x, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

        def draw_leg(name: str) -> None:
            info = pivots[name]
            px, py = info["pivot"]
            kx, ky = info["knee"]
            sole_y = info["sole_y"]
            ang_d, lift, knee_ang_d = kin[name]
            rad = math.radians(ang_d)
            l_hip_sole = sole_y - py
            stance_comp = l_hip_sole * (1.0 - math.cos(rad)) if lift == 0.0 else 0.0
            leg_dy = lift + stance_comp + (body_dy * (0.30 if lift == 0.0 else 0.80) if wb > 0.01 else 0.0)

            cr.save()
            cr.translate(0.0, leg_dy)
            if abs(knee_ang_d) > 0.2:
                vx, vy = kx - px, ky - py
                rkx = px + vx * math.cos(rad) - vy * math.sin(rad)
                rky = py + vx * math.sin(rad) + vy * math.cos(rad)
                cr.save()
                cr.translate(rkx, rky)
                cr.rotate(math.radians(ang_d + knee_ang_d))
                cr.translate(-kx, -ky)
                self._paint_rig_surface(cr, self._rig_surfaces[f"{name}_lower"])
                cr.restore()

                cr.save()
                cr.translate(px, py)
                cr.rotate(rad)
                cr.translate(-px, -py)
                self._paint_rig_surface(cr, self._rig_surfaces[f"{name}_upper"])
                cr.restore()
            else:
                cr.translate(px, py)
                cr.rotate(rad)
                cr.translate(-px, -py)
                self._paint_rig_surface(cr, self._rig_surfaces[f"{name}_full"])
            cr.restore()

        def paint_all_layers() -> None:
            cr.save()
            cr.translate(draw_x, draw_y)
            cr.scale(sc_x, sc_y)

            if wb > 0.05:
                for leg_name in ("fr", "br", "fl", "bl"):
                    draw_foot_shadow(leg_name)

            # Rear / far-side legs
            draw_leg("fr")
            draw_leg("br")

            # Tail behind rump
            tx, ty = pivots["tail"]["pivot"]
            cr.save()
            cr.translate(0.0, body_dy)
            cr.translate(tx, ty)
            cr.rotate(tail_rot)
            cr.translate(-tx, -ty)
            self._paint_rig_surface(cr, self._rig_surfaces["tail"])
            cr.restore()

            # Solid photorealistic body, head, ear, garland, Tilakam & markings + live trunk sway
            cr.save()
            cr.translate(0.0, body_dy)
            cr.translate(320.0, 260.0)
            cr.rotate(body_rot)
            cr.translate(-320.0, -260.0)
            if use_live_trunk:
                self._paint_rig_surface(cr, self._rig_surfaces["body_idle"])
                tr_x, tr_y = pivots["trunk"]["pivot"]
                cr.save()
                cr.translate(tr_x, tr_y)
                cr.rotate(trunk_rot)
                cr.translate(-tr_x, -tr_y)
                self._paint_rig_surface(cr, self._rig_surfaces["trunk"])
                cr.restore()
            else:
                self._paint_rig_surface(cr, self._rig_surfaces["body"])
            if (pet.blink or pet.eyelid_close >= 0.45) and "eye_blink" in self._rig_surfaces:
                self._paint_rig_surface(cr, self._rig_surfaces["eye_blink"])
            cr.restore()

            # Foreground legs with feathered hip/shoulder caps
            draw_leg("fl")
            draw_leg("bl")
            cr.restore()

        photo_flip = -facing
        cr.save()
        cr.translate(0.0, 46.0)
        cr.scale(photo_flip, 1.0)

        paint_all_layers()

        # Subtle time-of-day ambient tint matching static sprites
        tint: tuple[float, float, float, float] | None = None
        if pet.time_period == TIME_MORNING:
            tint = (1.0, 0.90, 0.65, 0.05)
        elif pet.time_period == TIME_EVENING:
            tint = (1.0, 0.68, 0.36, 0.08)
        elif pet.time_period == TIME_NIGHT:
            tint = (0.14, 0.20, 0.42, 0.13)
        if tint is not None:
            cr.push_group()
            paint_all_layers()
            cr.set_operator(cairo.OPERATOR_ATOP)
            cr.set_source_rgba(*tint)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
            cr.pop_group_to_source()
            cr.paint()
        cr.restore()

    def _get_photo_sprite(self, pose: str) -> cairo.ImageSurface | None:
        if pose in self._photo_cache:
            return self._photo_cache[pose]
        path = os.path.join(ASSET_DIR, f"elephant_photo_{pose}.png")
        surf: cairo.ImageSurface | None = None
        if os.path.isfile(path):
            try:
                surf = cairo.ImageSurface.create_from_png(path)
            except Exception:
                surf = None
        self._photo_cache[pose] = surf
        return surf

    def _pick_photo_sprite(self, pet: PetState) -> tuple[cairo.ImageSurface, str]:
        """Choose the most lifelike photo pose for the current angle, state, action, & idle phase."""
        candidates: list[str] = []
        ang = getattr(pet, "facing_angle", 1.0)
        has_front = self._get_photo_sprite("front") is not None
        has_quarter = self._get_photo_sprite("quarter") is not None

        if pet.state == STATE_SLEEP:
            candidates.append("sleep")
        elif pet.action == "eat":
            progress = max(
                0.0,
                min(1.0, (FOOD_VISIBLE_TICKS - pet.food_ticks_left) / max(1, FOOD_VISIBLE_TICKS)),
            )
            candidates.extend(["play", "eat", "happy"] if progress < 0.30 else ["eat", "happy", "stand"])
        elif pet.action == "toy":
            candidates.extend(["happy", "play"] if pet.toy_bump_ticks > 4 else ["play", "stand"])
        elif pet.action == "dance":
            beat = (pet.frame // 10) % 4
            if beat in (0, 2):
                candidates.append("happy")
            elif beat == 1:
                candidates.append("play")
            else:
                candidates.append("stand")
        elif pet.action in ("spray", "bubbles", "trumpet", "wave", "flap", "spin"):
            candidates.append("happy")
        elif pet.action == "namaskaram":
            candidates.extend(["front_happy", "front", "happy"] if has_front else ["happy"])
        elif pet.action == "yawn":
            candidates.extend(["front_blink", "blink", "stand"] if has_front else ["blink", "stand"])
        elif pet.reaction in ("happy", "head_tickled", "surprise", "body_tickled"):
            if has_front and ang < 0.45:
                candidates.extend(["front_happy", "happy"])
            else:
                candidates.append("happy")
        elif pet.reaction in ("trunk_tickled", "foot_tapped", "tail_tickled", "ear_tickled"):
            candidates.extend(["play", "happy"])
        elif pet.state == STATE_SIT:
            if has_front and ang < 0.45:
                candidates.extend(["front_sit", "sit"])
            else:
                candidates.append("sit")
        elif pet.state == STATE_WALK:
            if has_quarter and ang < 0.68:
                candidates.extend(["quarter", "stand"])
            else:
                candidates.append("stand")
        elif pet.state == STATE_STAND:
            if has_quarter and 0.30 <= ang < 0.72:
                candidates.extend(["quarter", "front", "stand"])
            elif has_front and ang < 0.30:
                if pet.blink or pet.eyelid_close >= 0.45:
                    candidates.extend(["front_blink", "front", "blink"])
                elif pet.idle_reaction_ticks > 0 and pet.idle_reaction_type == "trunk":
                    candidates.extend(["front_happy", "front"])
                elif pet.music_bobbing:
                    candidates.extend(["front_happy" if (pet.frame // 18) % 2 == 0 else "front", "front"])
                else:
                    candidates.append("front")
            else:
                if pet.blink or pet.eyelid_close >= 0.45:
                    candidates.append("blink")
                elif pet.idle_reaction_ticks > 0:
                    if pet.idle_reaction_type == "trunk":
                        candidates.append("happy")
                    elif pet.idle_reaction_type in ("ear", "tail"):
                        candidates.append("play")
                elif pet.music_bobbing:
                    candidates.append("happy" if (pet.frame // 18) % 2 == 0 else "stand")
        candidates.append("stand")

        for pose in candidates:
            surf = self._get_photo_sprite(pose)
            if surf is not None:
                return (surf, pose)
        raise FileNotFoundError("elephant_photo_stand.png not available")

    def _draw_photo_elephant(
        self,
        cr: cairo.Context,
        pet: PetState,
        facing: float,
        scale: float,
    ) -> None:
        """Render the photorealistic baby elephant sprite with real multi-pose living motion."""
        has_front = self._get_photo_sprite("front") is not None
        ang = getattr(pet, "facing_angle", 1.0)
        use_rig_idle = (
            (not has_front or ang >= 0.72)
            and pet.state == STATE_STAND
            and pet.action is None
            and pet.reaction is None
            and pet.idle_reaction_ticks <= 0
            and not pet.music_bobbing
        )
        if (pet.state == STATE_WALK and (not self._get_photo_sprite("quarter") or ang >= 0.68) or use_rig_idle) and self._ensure_photo_rig():
            self._draw_photo_rig_walk(cr, pet, facing)
            return

        surf, pose = self._pick_photo_sprite(pet)
        img_w = max(1, surf.get_width())
        img_h = max(1, surf.get_height())

        target_h, garland_nx, sole_ratio = PHOTO_POSE_METRICS.get(
            pose, (80.0, 0.326, 525.0 / 537.0)
        )
        target_w = target_h * (img_w / img_h)

        sx = 1.0
        sy = 1.0
        rot_deg = 0.0
        lift_y = 0.0
        shift_x = 0.0
        tint_rgba: tuple[float, float, float, float] | None = None

        if pet.state == STATE_SLEEP:
            breath = math.sin(pet.frame * SLEEP_BREATH_SPEED * 0.72) * 0.019
            if pose == "sleep":
                sx = 1.0 + breath * 0.45
                sy = 1.0 - breath
            else:
                sx = 1.10 + breath * 0.6
                sy = 0.80 - breath
                rot_deg = -2.8
                lift_y = 2.0
                tint_rgba = (0.12, 0.14, 0.28, 0.18)
        elif pet.state == STATE_SIT:
            breath = math.sin(pet.frame * 0.05) * 0.010
            if pose == "sit":
                sx = 1.0 - breath * 0.35
                sy = 1.0 + breath
            else:
                sx = 1.07 - breath * 0.5
                sy = 0.88 + breath
                lift_y = 1.5
        elif pet.state == STATE_WALK:
            bounce = abs(math.sin(pet.leg_phase))
            if pose in ("walk1", "walk2", "walk3", "walk4"):
                # Subtle natural footstep cadence synced with the real 4-frame leg gait
                lift_y = -bounce * 1.15
                rot_deg = math.sin(pet.leg_phase) * 0.85
                sx = 1.0 + (1.0 - bounce) * 0.010
                sy = 1.0 - (1.0 - bounce) * 0.008
            else:
                lift_y = -bounce * 2.2
                rot_deg = math.sin(pet.leg_phase) * 2.4
        else:
            breath = math.sin(pet.frame * 0.052) * 0.012
            sx = 1.0 - breath * 0.4
            sy = 1.0 + breath

        # Expressive action micro-motion (gentle — real poses carry the silhouette!)
        if pet.action == "dance":
            rot_deg += math.sin(pet.frame * 0.28) * 2.6
            lift_y -= abs(math.sin(pet.frame * 0.28)) * 2.4
        elif pet.action == "eat":
            chew = abs(math.sin(pet.frame * 0.42))
            sy *= 1.0 + chew * 0.024
            sx *= 1.0 - chew * 0.014
        elif pet.action == "yawn":
            stretch = math.sin(min(1.0, (95 - pet.action_ticks_left) / 26.0) * math.pi * 0.5)
            sy *= 1.0 + 0.036 * stretch
            sx *= 1.0 - 0.018 * stretch
        elif pet.action == "toy" and pet.toy_bump_ticks > 0:
            lunge = math.sin((pet.toy_bump_ticks / 14.0) * math.pi)
            shift_x = 3.2 * lunge
            lift_y -= 1.8 * lunge
        elif pet.music_bobbing and pet.action is None and pet.state in (STATE_STAND, STATE_SIT):
            bob_beat = abs(math.sin(pet.frame * 0.24))
            sy *= 1.0 - bob_beat * 0.018
            sx *= 1.0 + bob_beat * 0.012
            lift_y -= bob_beat * 1.1
        elif pet.reaction == "head_tickled":
            rot_deg += math.sin(pet.frame * 0.45) * 2.2
        elif pet.reaction == "surprise":
            lift_y -= 3.8 * max(0.0, math.sin(pet.frame * 0.5))
            sy *= 1.04
            sx *= 0.97

        # Photo faces LEFT naturally (direction < 0 -> unflipped; direction >= 0 -> mirrored).
        # Centered front/back poses stay unmirrored with subtle 2.5D cursor parallax lean!
        is_centered_pose = pose in ("front", "front_blink", "front_happy", "front_sit", "back")
        if is_centered_pose:
            photo_flip = 1.0
            if pet.pointer_hovering and not pet.dragging:
                shift_x -= pet.hover_x * 2.2
                rot_deg += pet.hover_x * 1.4
        else:
            photo_flip = -facing

        cr.save()
        cr.translate(0.0, 46.0 + lift_y)
        cr.rotate(math.radians(rot_deg))
        cr.scale(photo_flip * sx, sy)

        # Anchor centered poses symmetrically at x=0; quarter halfway; side by garland center!
        if is_centered_pose:
            draw_x = -target_w * 0.5 - shift_x
        elif pose == "quarter":
            draw_x = (PHOTO_GARLAND_ANCHOR_X * 0.5) - garland_nx * target_w - shift_x
        else:
            draw_x = PHOTO_GARLAND_ANCHOR_X - garland_nx * target_w - shift_x
        draw_y = -target_h * sole_ratio
        sc_x = target_w / img_w
        sc_y = target_h / img_h

        def _paint_sprite() -> None:
            cr.save()
            cr.translate(draw_x, draw_y)
            cr.scale(sc_x, sc_y)
            pat = cairo.SurfacePattern(surf)
            pat.set_filter(cairo.FILTER_GOOD)
            cr.set_source(pat)
            cr.paint()
            cr.restore()

        if tint_rgba is not None:
            cr.push_group()
            _paint_sprite()
            cr.set_operator(cairo.OPERATOR_ATOP)
            cr.set_source_rgba(*tint_rgba)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
            cr.pop_group_to_source()
            cr.paint()
        else:
            _paint_sprite()

        # Subtle warm sunlight / cozy evening / gentle night ambient tint across sprite alpha
        if pet.time_period == TIME_MORNING:
            cr.save()
            cr.set_operator(cairo.OPERATOR_ATOP)
            cr.set_source_rgba(1.0, 0.90, 0.65, 0.05)
            cr.rectangle(draw_x - 2, draw_y - 2, target_w + 4, target_h + 4)
            cr.fill()
            cr.restore()
        elif pet.time_period == TIME_EVENING:
            cr.save()
            cr.set_operator(cairo.OPERATOR_ATOP)
            cr.set_source_rgba(1.0, 0.68, 0.36, 0.08)
            cr.rectangle(draw_x - 2, draw_y - 2, target_w + 4, target_h + 4)
            cr.fill()
            cr.restore()
        elif pet.time_period == TIME_NIGHT:
            cr.save()
            cr.set_operator(cairo.OPERATOR_ATOP)
            cr.set_source_rgba(0.14, 0.20, 0.42, 0.13)
            cr.rectangle(draw_x - 2, draw_y - 2, target_w + 4, target_h + 4)
            cr.fill()
            cr.restore()

        cr.restore()

    def _place_overlay_y(
        self,
        pet: PetState,
        overlay_h: float,
        offset_above: float = 38.0,
        offset_below: float = 52.0,
    ) -> tuple[float, bool]:
        """Return (window_y, placed_below), flipping below when near the top screen edge."""
        geo = pet.geometry
        scale = geo.scale
        above_y = geo.origin_y - offset_above * scale - overlay_h
        if pet.y + above_y < pet.screen_y + 4.0:
            below_y = geo.origin_y + offset_below * scale
            max_win_y = geo.win_h - overlay_h - 4.0
            max_screen_y = pet.screen_y + pet.screen_h - pet.y - overlay_h - 4.0
            return (max(4.0, min(below_y, max_win_y, max_screen_y)), True)
        return (max(4.0, above_y), False)

    def compute_quick_bar_layout(self, pet: PetState) -> QuickBarLayout:
        geo = pet.geometry
        scale = geo.scale
        btn_size = max(19.0, 11.2 * scale)
        gap = max(3.0, 1.8 * scale)
        pad_x = max(5.0, 3.0 * scale)
        pad_y = max(3.5, 2.0 * scale)
        count = len(QUICK_BAR_ACTIONS)
        bar_w = count * btn_size + (count - 1) * gap + pad_x * 2
        bar_h = btn_size + pad_y * 2
        bx = max(4.0, min(geo.win_w - bar_w - 4.0, geo.origin_x - bar_w / 2.0))
        by, _ = self._place_overlay_y(pet, bar_h, offset_above=46.0, offset_below=52.0)
        buttons: dict[str, Rect] = {}
        for idx, act in enumerate(QUICK_BAR_ACTIONS):
            buttons[act] = Rect(bx + pad_x + idx * (btn_size + gap), by + pad_y, btn_size, btn_size)
        return QuickBarLayout(Rect(bx, by, bar_w, bar_h), buttons)

    def compute_reminder_layout(self, pet: PetState, cr: cairo.Context) -> ReminderBubbleLayout:
        geo = pet.geometry
        scale = geo.scale
        font_size = max(10.0, 6.1 * scale)
        btn_font_size = max(9.0, 5.4 * scale)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_size)
        text = pet.reminders.text
        ext = cr.text_extents(text)
        icon_space = font_size * 1.15

        cr.set_font_size(btn_font_size)
        yes_label = "Done \u2713" if pet.reminders.prompt_kind == WaterReminderController.KIND_BREAK else "Drank \u2713"
        snooze_label = "Later"
        yes_ext = cr.text_extents(yes_label)
        snooze_ext = cr.text_extents(snooze_label)

        pad_x = 8.0 * (scale / 2.0)
        pad_y = 6.0 * (scale / 2.0)
        btn_pad_x = 7.0 * (scale / 2.0)
        btn_h = max(18.0, 10.5 * scale)
        btn_gap = 6.0 * (scale / 2.0)

        yes_w = yes_ext.width + btn_pad_x * 2
        snooze_w = snooze_ext.width + btn_pad_x * 2
        row_w = yes_w + btn_gap + snooze_w

        bw = max(ext.width + icon_space, row_w) + pad_x * 2
        bh = ext.height + 5.0 * (scale / 2.0) + btn_h + pad_y * 2

        bx = max(4.0, min(geo.win_w - bw - 4.0, geo.origin_x - bw / 2.0))
        by, placed_below = self._place_overlay_y(pet, bh, offset_above=38.0, offset_below=52.0)

        btn_y = by + bh - pad_y - btn_h
        row_x = bx + (bw - row_w) / 2.0
        yes_rect = Rect(row_x, btn_y, yes_w, btn_h)
        snooze_rect = Rect(row_x + yes_w + btn_gap, btn_y, snooze_w, btn_h)
        bubble_rect = Rect(bx, by, bw, bh)
        return ReminderBubbleLayout(bubble_rect, yes_rect, snooze_rect, placed_below=placed_below)

    def draw(self, cr: cairo.Context, pet: PetState) -> None:
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        eff_alpha = pet.effective_opacity()
        if eff_alpha <= 0.01:
            self.last_reminder_layout = None
            self.last_quick_bar_layout = None
            self.last_undo_layout = None
            self.last_tour_layout = None
            self.last_focus_pill_rect = None
            return

        use_group = eff_alpha < 0.999
        if use_group:
            cr.push_group()

        pal = get_theme(pet.config.theme)
        geo = pet.geometry
        scale = geo.scale
        base_x = geo.origin_x
        base_y = geo.origin_y
        bob = self._compute_bob(pet) * scale
        dance_sway = (
            math.sin(pet.frame * 0.28) * 3.8 * scale if pet.action == "dance" else 0.0
        )

        if pet.config.water_count_today >= pet.config.daily_water_goal:
            self._draw_goal_aura(cr, base_x, base_y + 10.0 * scale, scale, pet.frame)
        elif pet.config.pet_style == "photo" and pet.focus.is_focusing:
            # Calm warm breathing Focus halo behind the real elephant
            pulse = 0.65 + 0.35 * math.sin(pet.frame * 0.055)
            cr.save()
            fgrad = cairo.RadialGradient(base_x, base_y + 8.0 * scale, 12.0 * scale, base_x, base_y + 8.0 * scale, 56.0 * scale)
            fgrad.add_color_stop_rgba(0.0, 0.38, 0.72, 1.0, 0.16 * pulse)
            fgrad.add_color_stop_rgba(0.6, 0.30, 0.62, 0.96, 0.06 * pulse)
            fgrad.add_color_stop_rgba(1.0, 0.30, 0.62, 0.96, 0.0)
            cr.set_source(fgrad)
            cr.new_path()
            cr.arc(base_x, base_y + 8.0 * scale, 56.0 * scale, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

        # Ground contact shadow
        jump_lift = max(0.0, -bob / max(scale, 0.1))
        shadow_scale = max(0.65, 1.0 - jump_lift * 0.04)
        shadow_alpha = max(0.11, 0.24 - jump_lift * 0.015)
        if pet.state in (STATE_SIT, STATE_SLEEP):
            shadow_scale *= 1.08
            shadow_alpha = min(0.28, shadow_alpha + 0.04)

        use_photo = (
            pet.config.pet_style == "photo"
            and self._get_photo_sprite("stand") is not None
        )
        front_active = (
            use_photo
            and self._get_photo_sprite("front") is not None
            and getattr(pet, "facing_angle", 1.0) < 0.30
            and pet.state in (STATE_STAND, STATE_SIT)
            and pet.action is None
            and pet.reaction is None
        )
        shadow_radius = (
            (
                28.0 if front_active
                else (48.0 if pet.state == STATE_SLEEP else (45.0 if pet.action == "toy" else 41.0))
            )
            if use_photo
            else 36.0
        ) * scale * shadow_scale
        shadow_x_shift = (
            math.sin(pet.leg_phase) * 1.6 * scale
            if (use_photo and pet.state == STATE_WALK)
            else dance_sway * 0.5
        )

        cr.save()
        cr.translate(base_x + shadow_x_shift, base_y + 47.0 * scale)
        cr.scale(1.0, 0.24)
        grad = cairo.RadialGradient(0, 0, 2, 0, 0, shadow_radius)
        grad.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, shadow_alpha)
        grad.add_color_stop_rgba(0.7, 0.0, 0.0, 0.0, shadow_alpha * 0.55)
        grad.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(0, 0, shadow_radius, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        # Smooth non-singular horizontal flip (plus graceful spin twirl)
        facing = pet.facing_scale
        if pet.action == "spin":
            spin_t = max(0.0, min(1.0, (60 - pet.action_ticks_left) / 60.0))
            facing = math.cos(spin_t * 2.0 * math.pi) * (1.0 if pet.direction >= 0 else -1.0)
        if abs(facing) < 0.08:
            facing = 0.08 if (facing >= 0 if pet.action == "spin" else pet.direction >= 0) else -0.08

        feet_anchor_y = 46.0 * scale
        cr.save()
        cr.translate(base_x + dance_sway, base_y + bob + feet_anchor_y)
        cr.scale(pet.scale_x, pet.scale_y)
        if pet.action == "dance":
            cr.rotate(math.radians(math.sin(pet.frame * 0.28) * 4.5))
        elif pet.action == "namaskaram":
            bow_t = max(0.0, min(1.0, (85 - pet.action_ticks_left) / 85.0))
            bow_amt = math.sin(bow_t * math.pi)
            bow_dir = 1.0 if pet.direction >= 0 else -1.0
            cr.rotate(math.radians(bow_dir * 6.5 * bow_amt))
        cr.translate(0.0, -feet_anchor_y)

        if use_photo:
            cr.scale(scale, scale)
            if pet.state != STATE_SLEEP:
                self._draw_dust_puffs(cr, pet)
            self._draw_photo_elephant(cr, pet, facing, scale)
            cr.scale(facing, 1.0)
            if pet.state == STATE_SLEEP:
                if pet.time_period == TIME_NIGHT:
                    self._draw_night_ambience(cr, pet)
                self._draw_sleep_zs(cr, pet)
            else:
                self._draw_food_if_eating(cr, pet)
                self._draw_toy(cr, pet)
                self._draw_droplets(cr, pet)
                self._draw_soap_bubbles(cr, pet)
                self._draw_notes(cr, pet)
        else:
            cr.scale(facing * scale, scale)

            sit = pet.state == STATE_SIT
            sleeping = pet.state == STATE_SLEEP
            breathe = self._compute_breathe(pet)
            outfit = pet.active_outfit()

            if sleeping:
                head_y = -6.0
                self._draw_tail(cr, pal, pet, sit=False, sleeping=True)
                self._draw_tucked_sleep_feet(cr, pal)
                self._draw_body(cr, pal, pet, sit=False, sleeping=True, breathe_amt=breathe)
                self._draw_ears(cr, pal, head_y, EAR_IDLE_FLAP * 0.45, pet)
                self._draw_head(cr, pal, head_y, sleeping=True, shake_x=0.0)
                self._draw_trunk(cr, pal, pet, head_y, sleeping=True)
                self._draw_face(cr, pal, pet, head_y, shake_x=0.0, sleeping=True)
                if pet.config.show_tilakam:
                    self._draw_tilakam(cr, 18.0 + 10.6, head_y - 7.0, scale=0.72, rot_deg=0.0)
                    self._draw_brow_tripundra(cr, 18.0 + 11.2, head_y - 0.8, scale=0.72)
                if pet.config.show_jewelry and outfit != "scarf":
                    self._draw_neck_garland(cr, 18.0, head_y + 15.0)
                self._draw_outfit(cr, outfit, 18.0, head_y, sleeping=True)
                if pet.time_period == TIME_NIGHT:
                    self._draw_night_ambience(cr, pet)
                self._draw_sleep_zs(cr, pet)
            else:
                head_y = -10.0 + (SIT_HEAD_DROP if sit else 0.0)
                head_shake = 0.0
                if pet.reaction == "head_tickled":
                    head_shake = 1.2 * math.sin(pet.frame * 0.42)
                elif pet.reaction == "surprise":
                    head_shake = 0.45 * math.sin(pet.frame * 0.55)
                elif pet.action == "yawn":
                    head_y -= 2.2 * math.sin(min(1.0, (95 - pet.action_ticks_left) / 28.0) * math.pi * 0.5)
                elif pet.state == STATE_WALK:
                    head_y += 0.25 * math.sin(pet.leg_phase)
                elif (
                    pet.state in (STATE_STAND, STATE_SIT)
                    and pet.reaction is None
                    and pet.action is None
                    and pet.idle_reaction_ticks <= 0
                ):
                    head_y += 0.22 * math.sin(pet.frame * 0.025)

                flap_amt = self._compute_ear_flap(pet)

                self._draw_dust_puffs(cr, pet)
                self._draw_tail(cr, pal, pet, sit=sit, sleeping=False)
                self._draw_legs(cr, pal, pet, sit=sit)
                self._draw_body(cr, pal, pet, sit=sit, sleeping=False, breathe_amt=breathe)
                self._draw_ears(cr, pal, head_y, flap_amt, pet)
                self._draw_head(cr, pal, head_y, sleeping=False, shake_x=head_shake)
                self._draw_trunk(cr, pal, pet, head_y, sleeping=False)
                self._draw_face(cr, pal, pet, head_y, shake_x=head_shake, sleeping=False)
                if pet.config.show_tilakam:
                    self._draw_tilakam(cr, 18.0 + head_shake + 11.0, head_y - 7.8, scale=0.78, rot_deg=0.0)
                    self._draw_brow_tripundra(cr, 18.0 + head_shake + 11.6, head_y - 1.2, scale=0.78)
                if pet.config.show_jewelry and outfit != "scarf":
                    self._draw_neck_garland(cr, 18.0 + head_shake, head_y + 16.0)
                self._draw_outfit(cr, outfit, 18.0 + head_shake, head_y, sleeping=False)
                self._draw_food_if_eating(cr, pet)
                self._draw_toy(cr, pet)
                self._draw_droplets(cr, pet)
                self._draw_soap_bubbles(cr, pet)
                self._draw_notes(cr, pet)

        self._draw_hearts(cr, pet)
        self._draw_sparkles(cr, pet)
        self._draw_confetti(cr, pet)
        self._draw_petals(cr, pet)
        if pet.hovered_part and pet.hover_alpha > 0.05 and not pet.dragging:
            self._draw_hover_glow(cr, pet.hovered_part, pet.hover_alpha, is_photo=use_photo)
        cr.restore()

        # 20-20-20 visual eye-break ring behind overlays
        if pet.eye_break_ticks_left > 0:
            self._draw_eye_break_ring(cr, pet, base_x, base_y, scale)

        # Crisp unmirrored window-space overlays (priority order)
        self.last_reminder_layout = None
        self.last_quick_bar_layout = None
        self.last_undo_layout = None
        self.last_tour_layout = None
        self.last_focus_pill_rect = None

        if pet.onboarding_step is not None and not pet.reminders.prompt_active:
            self.last_tour_layout = self._draw_tour_bubble(cr, pet)
        elif pet.reminders.prompt_active:
            self.last_reminder_layout = self.compute_reminder_layout(pet, cr)
            self._draw_reminder_bubble(cr, pet, self.last_reminder_layout)
        elif pet.undo_ticks_left > 0:
            self.last_undo_layout = self._draw_undo_pill(cr, pet)
        elif pet.reaction_text:
            self._draw_speech_bubble(cr, pet, pet.reaction_text)
        elif pet.config.quick_bar_enabled and pet.hover_alpha > 0.05 and not pet.ghost_mode:
            self.last_quick_bar_layout = self.compute_quick_bar_layout(pet)
            self._draw_quick_bar(cr, pet, self.last_quick_bar_layout)
            self._draw_status_micro_pill(cr, pet, self.last_quick_bar_layout.bar_rect)
        elif pet.focus.active:
            self.last_focus_pill_rect = self._draw_focus_pill(cr, pet)

        if (
            not use_photo
            and pet.action in GESTURE_ICONS
            and not pet.reminders.prompt_active
            and not pet.focus.active
            and self.last_quick_bar_layout is None
            and self.last_tour_layout is None
        ):
            self._draw_icon_badge(cr, pet, pet.action)

        if use_group:
            cr.pop_group_to_source()
            cr.paint_with_alpha(eff_alpha)

    # ------------------------------------------------------------------
    # Motion helpers
    # ------------------------------------------------------------------
    def _compute_bob(self, pet: PetState) -> float:
        if pet.action == "dance":
            return -3.2 * abs(math.sin(pet.frame * 0.28))
        if pet.music_bobbing and pet.action is None and pet.state in (STATE_STAND, STATE_SIT):
            return -1.0 * abs(math.sin(pet.frame * 0.24))
        if pet.state == STATE_WALK:
            return WALK_BODY_BOB * math.sin(pet.leg_phase * 2.0)
        if pet.state == STATE_STAND and pet.walk_stop_phase != 0.0:
            return 1.3 * math.sin(pet.walk_stop_phase * 2.0)
        if pet.state == STATE_SLEEP:
            return SLEEP_BREATH_AMOUNT * math.sin(pet.frame * SLEEP_BREATH_SPEED)
        if pet.reaction == "happy":
            return -HAPPY_BOUNCE_AMOUNT * 0.65 * abs(math.sin(pet.frame * 0.34))
        if pet.reaction == "surprise":
            return -SURPRISE_BOUNCE_AMOUNT * 0.72 * abs(math.sin(pet.frame * 0.42))
        if pet.reaction in ("trunk_tickled", "head_tickled"):
            return -0.55 * abs(math.sin(pet.frame * 0.35))
        return 0.0

    def _compute_breathe(self, pet: PetState) -> float:
        if pet.state in (STATE_STAND, STATE_SIT, STATE_SLEEP) and pet.reaction is None and pet.action is None:
            return 0.8 * math.sin(pet.frame * 0.04)
        if pet.action == "yawn":
            return 1.8 * math.sin(pet.frame * 0.07)
        return 0.0

    def _compute_ear_flap(self, pet: PetState) -> float:
        if pet.action == "dance":
            return 15.0 * math.sin(pet.frame * 0.35)
        if pet.action == "flap":
            return 16.0 * math.sin(pet.frame * 0.5)
        if pet.reaction == "happy":
            return 9.0 * math.sin(pet.frame * 0.45)
        if pet.reaction == "surprise":
            return 14.0 * math.sin(pet.frame * 0.65)
        if pet.reaction == "ear_tickled":
            return 13.0 * math.sin(pet.frame * 0.58)
        if pet.music_bobbing and pet.action is None and pet.state in (STATE_STAND, STATE_SIT):
            return 8.5 * math.sin(pet.frame * 0.24)
        if pet.state == STATE_STAND and pet.idle_reaction_type == "ear" and pet.idle_reaction_ticks > 0:
            return EAR_IDLE_FLAP * 1.35 * math.sin(pet.frame * 0.25)
        if pet.state == STATE_WALK:
            return EAR_WALK_FLAP * math.sin(pet.leg_phase)
        return EAR_IDLE_FLAP * math.sin(pet.frame * 0.08)

    # ------------------------------------------------------------------
    # Anatomy
    # ------------------------------------------------------------------
    def _draw_tail(self, cr: cairo.Context, pal: ThemePalette, pet: PetState, sit: bool, sleeping: bool) -> None:
        if pet.reaction == "tail_tickled":
            sway = 5.5 * math.sin(pet.frame * 0.34)
        elif pet.action == "dance":
            sway = 6.0 * math.sin(pet.frame * 0.28)
        elif pet.state == STATE_WALK:
            sway = TAIL_WALK_SWING * math.sin(pet.leg_phase + math.pi)
        elif sleeping:
            sway = 0.7 * math.sin(pet.frame * 0.025)
        elif sit:
            sway = 0.5 * math.sin(pet.frame * 0.025)
        elif pet.idle_reaction_type == "tail" and pet.idle_reaction_ticks > 0:
            sway = 4.2 * math.sin(pet.frame * 0.22)
        else:
            sway = 1.3 * math.sin(pet.frame * 0.03)

        cr.save()
        cr.set_source_rgb(*pal.skin_dark)
        cr.set_line_width(2.4)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path()
        cr.move_to(-32, 13)
        cr.curve_to(-41, 18, -41, 29 + sway, -35, 34 + sway)
        cr.stroke()

        _draw_shaded_ellipse(cr, -34.5, 35.5 + sway, 2.7, 3.2, pal.skin_dark, pal.skin_deep, (0.14, 0.15, 0.18))
        cr.set_source_rgba(pal.skin_deep[0], pal.skin_deep[1], pal.skin_deep[2], 0.85)
        cr.set_line_width(1.1)
        for ox in (-1.4, 0.0, 1.4):
            cr.new_path()
            cr.move_to(-34.5 + ox * 0.6, 36.5 + sway)
            cr.line_to(-34.5 + ox * 1.3, 39.2 + sway)
            cr.stroke()
        cr.restore()

    def _draw_tucked_sleep_feet(self, cr: cairo.Context, pal: ThemePalette) -> None:
        for fx, fy in ((-19.0, 42.5), (15.0, 43.0)):
            _draw_shaded_ellipse(cr, fx, fy, 7.0, 3.6, pal.skin, pal.skin_dark, pal.skin_deep)
            self._draw_toenails(cr, fx + 2.2, fy + 2.1, count=2)

    def _draw_toenails(self, cr: cairo.Context, cx: float, cy: float, count: int = 2) -> None:
        cr.save()
        cr.set_source_rgb(*TOENAIL)
        spacing = 2.6
        start_x = cx - ((count - 1) * spacing) / 2.0 + 1.0
        for i in range(count):
            cr.new_path()
            cr.arc(start_x + i * spacing, cy, 1.05, math.pi, 2 * math.pi)
            cr.close_path()
            cr.fill()
        cr.restore()

    def _draw_legs(self, cr: cairo.Context, pal: ThemePalette, pet: PetState, sit: bool) -> None:
        foot_tap = 2.2 * math.sin(pet.frame * 0.28) if pet.reaction == "foot_tapped" else 0.0
        if sit:
            for x, y in ((-15, 40), (-2, 41), (12, 40)):
                tap = foot_tap * 0.75 if (pet.reaction == "foot_tapped" and x == 12) else 0.0
                _draw_shaded_ellipse(cr, x + tap, y, 4.6, 6.0, pal.skin_light, pal.skin, pal.skin_dark)
                _draw_shaded_ellipse(cr, x + 1 + tap, y + 6, 5.6, 2.6, pal.foot_light, pal.skin_dark, pal.skin_deep)
                self._draw_toenails(cr, x + 1 + tap, y + 6.5, count=2)
            return

        if pet.state == STATE_WALK:
            phase = pet.leg_phase
        elif pet.action == "dance":
            phase = pet.frame * 0.28
        elif pet.state == STATE_STAND:
            phase = pet.walk_stop_phase
        else:
            phase = 0.0

        left = math.sin(phase)
        right = math.sin(phase + math.pi)

        for x, y, movement in ((-20, 37, left), (-8, 38, right), (10, 38, right), (22, 37, left)):
            swing = movement * 1.35 + (foot_tap if pet.reaction == "foot_tapped" and x == 22 else 0.0)
            lift = max(0.0, movement) * 0.9 if (pet.state == STATE_WALK or pet.action == "dance") else 0.0
            lx = x + swing
            ly = y - lift
            _draw_shaded_ellipse(cr, lx, ly, 4.6, 8.2, pal.skin_light, pal.skin, pal.skin_dark, contour=pal.skin_deep)
            _draw_shaded_ellipse(cr, lx, ly + 8, 5.6, 2.6, pal.foot_light, pal.skin_dark, pal.skin_deep, contour=pal.skin_deep)
            self._draw_toenails(cr, lx, ly + 8.4, count=2)
            if pet.config.show_jewelry:
                self._draw_anklet_bells(cr, lx, ly + 5.6, swing)

    def _draw_body(
        self,
        cr: cairo.Context,
        pal: ThemePalette,
        pet: PetState,
        sit: bool,
        sleeping: bool,
        breathe_amt: float,
    ) -> None:
        shake = 1.8 * math.sin(pet.frame * 0.45) if pet.reaction == "body_tickled" else 0.0
        if sleeping:
            cx, cy, rx, ry = -2 + shake, 25 + breathe_amt, 35.5, 22.0
        elif sit:
            cx, cy, rx, ry = -3 + shake, 23 + SIT_BODY_DROP + breathe_amt, 36.5, 23.0
        else:
            cx, cy, rx, ry = -3 + shake, 21 + breathe_amt, 34.5, 21.0

        _draw_shaded_ellipse(cr, cx, cy, rx, ry, pal.skin_light, pal.skin, pal.skin_dark, contour=pal.skin_deep)

        # Subtle time-of-day ambient sheen
        tint = self._ambient_tint(pet.time_period)
        if tint is not None:
            tr, tg, tb, ta = tint
            cr.save()
            grad = cairo.RadialGradient(cx + rx * 0.25, cy - ry * 0.35, 0, cx, cy, rx * 1.15)
            grad.add_color_stop_rgba(0.0, tr, tg, tb, ta)
            grad.add_color_stop_rgba(1.0, tr, tg, tb, 0.0)
            cr.set_source(grad)
            cr.translate(cx, cy)
            cr.scale(rx, ry)
            cr.new_path()
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            cr.fill()

        cr.save()
        grad = cairo.RadialGradient(cx + 2, cy + 4, 0, cx + 2, cy + 4, 15.0)
        grad.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.22)
        grad.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(cx + 2, cy + 4, 15.0, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        if pet.config.show_tilakam:
            self._draw_body_marks(cr, cx - 9.0, cy - 1.5, scale=0.95)

    def _draw_ears(
        self,
        cr: cairo.Context,
        pal: ThemePalette,
        head_y: float,
        flap_amt: float,
        pet: PetState,
    ) -> None:
        cr.save()
        cr.translate(5, head_y - 1)
        _shaded_fill(cr, 3, 5, 16, 21, pal.ear_light, pal.ear_dark, pal.skin_deep, light_offset=(-0.3, -0.3))
        cr.new_path()
        cr.move_to(3, -13)
        cr.curve_to(-9, -14, -14, -5, -12, 6)
        cr.curve_to(-10, 17, -3, 23, 5, 19)
        cr.curve_to(12, 15, 14, 5, 11, -4)
        cr.curve_to(10, -10, 7, -13, 3, -13)
        cr.close_path()
        cr.fill()
        cr.restore()

        cr.save()
        cr.translate(2, head_y - 1)
        ear_flap = flap_amt
        if pet.state == STATE_STAND and pet.idle_reaction_type == "ear" and pet.idle_reaction_ticks > 0:
            ear_flap *= math.sin(pet.frame * 0.35)
        cr.rotate(math.radians(ear_flap * 0.35))

        _shaded_fill(cr, -1, 4, 22, 25, pal.ear_light, pal.ear_dark, pal.skin_deep, light_offset=(-0.3, -0.3))
        cr.new_path()
        cr.move_to(-1, -20)
        cr.curve_to(-18, -21, -25, -8, -23, 6)
        cr.curve_to(-21, 20, -10, 27, 2, 22)
        cr.curve_to(12, 17, 16, 4, 12, -8)
        cr.curve_to(9, -17, 5, -21, -1, -20)
        cr.close_path()
        cr.fill_preserve()
        cr.set_source_rgba(pal.skin_deep[0], pal.skin_deep[1], pal.skin_deep[2], 0.30)
        cr.set_line_width(0.8)
        cr.stroke()

        _shaded_fill(cr, -4, 2, 14, 17, pal.inner_ear_light, pal.inner_ear_base, pal.inner_ear_dark, light_offset=(-0.2, -0.2))
        cr.new_path()
        cr.move_to(-2, -14)
        cr.curve_to(-13, -14, -18, -5, -16, 5)
        cr.curve_to(-14, 15, -7, 20, 0, 16)
        cr.curve_to(7, 12, 9, 3, 7, -6)
        cr.curve_to(6, -11, 3, -14, -2, -14)
        cr.close_path()
        cr.fill()

        if pet.config.show_tilakam:
            self._draw_ear_marks(cr)
        cr.restore()

    def _draw_head(
        self,
        cr: cairo.Context,
        pal: ThemePalette,
        head_y: float,
        sleeping: bool,
        shake_x: float,
    ) -> None:
        head_x = 18 + shake_x
        rx = 16.5 if sleeping else 18.2
        ry = 15.5 if sleeping else 17.2
        _draw_shaded_ellipse(cr, head_x, head_y, rx, ry, pal.skin_light, pal.skin, pal.skin_dark, contour=pal.skin_deep)

        cr.save()
        cr.set_source_rgb(*pal.skin_dark)
        cr.set_line_width(1.2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for ox, tip_x, tip_y in ((-2, -4, -5), (0, 0.5, -6), (2, 4, -4.5)):
            cr.new_path()
            cr.move_to(head_x + ox - 1, head_y - ry + 1.5)
            cr.curve_to(
                head_x + ox - 1, head_y - ry - 1.5,
                head_x + tip_x - 1, head_y - ry + tip_y + 2.5,
                head_x + tip_x - 1, head_y - ry + tip_y + 1.5,
            )
            cr.stroke()
        cr.restore()

    def _draw_trunk(
        self,
        cr: cairo.Context,
        pal: ThemePalette,
        pet: PetState,
        head_y: float,
        sleeping: bool,
    ) -> None:
        if not sleeping and pet.action in ("wave", "spray", "trumpet", "dance", "yawn", "bubbles", "eat"):
            raise_amt = 28.0 + 3.0 * math.sin(pet.frame * 0.25)
            if pet.reaction == "happy":
                raise_amt += 2.5 * math.sin(pet.frame * 0.55)
            elif pet.reaction == "surprise":
                raise_amt += 5.0 * math.sin(pet.frame * 0.8)

            if pet.action == "eat":
                progress = max(0.0, min(1.0, (FOOD_VISIBLE_TICKS - pet.food_ticks_left) / max(1, FOOD_VISIBLE_TICKS)))
                # Reach out to grab, then curl up to the mouth
                if progress < 0.35:
                    t = progress / 0.35
                    p0 = (29.0, head_y + 7.0)
                    p1 = (38.0 + t * 6.0, head_y + 14.0)
                    p2 = (44.0 + t * 4.0, head_y + 22.0 - t * 2.0)
                else:
                    t = (progress - 0.35) / 0.65
                    chew = math.sin(pet.frame * 0.45) * 1.5
                    p0 = (29.0, head_y + 7.0)
                    p1 = (42.0 - t * 6.0, head_y + 14.0 - t * 5.0)
                    p2 = (46.0 - t * 18.0, head_y + 20.0 - t * 10.0 + chew)
                tip_r = 3.2
            elif pet.action == "dance":
                wave = math.sin(pet.frame * 0.35) * 6.0
                p0 = (29.0, head_y + 7.0)
                p1 = (38.0 + wave * 0.4, head_y - 10.0)
                p2 = (42.0 + wave, head_y - 28.0)
                tip_r = 3.2
            elif pet.action == "yawn":
                p0 = (29.0, head_y + 7.0)
                p1 = (40.0, head_y - 4.0)
                p2 = (45.0, head_y - 18.0)
                tip_r = 3.3
            else:
                p0 = (29.0, head_y + 7.0)
                p1 = (38.0, head_y - raise_amt * 0.45)
                p2 = (42.0, head_y - raise_amt)
                tip_r = 3.8 if pet.action == "trumpet" else 3.0
        else:
            if pet.state == STATE_WALK:
                sway = TRUNK_WALK_SWING * math.sin(pet.leg_phase + math.pi)
            elif sleeping:
                sway = 0.6 * math.sin(pet.frame * 0.05)
            else:
                sway = TRUNK_IDLE_SWING * math.sin(pet.frame * 0.05)

            if pet.reaction == "trunk_tickled":
                sway += 5.0 * math.sin(pet.frame * 0.42)
            elif pet.action == "toy" and pet.toy is not None:
                sway += 4.0
            elif pet.state == STATE_STAND and pet.idle_reaction_type == "trunk" and pet.idle_reaction_ticks > 0:
                sway += 1.8 * math.sin(pet.frame * 0.20)

            p0 = (29.0, head_y + 6.0)
            p1 = (35.0 + sway, head_y + (16.0 if sleeping else 18.0))
            p2 = (41.0 + sway, head_y + (26.0 if sleeping else 30.0))
            tip_r = 3.0

        _draw_tapered_trunk(cr, pal, p0, p1, p2, segments=20, base_r=7.0, tip_r=tip_r)
        if pet.config.show_tilakam:
            self._draw_tapered_trunk_marks(cr, p0, p1, p2)

    def _draw_face(
        self,
        cr: cairo.Context,
        pal: ThemePalette,
        pet: PetState,
        head_y: float,
        shake_x: float,
        sleeping: bool,
    ) -> None:
        head_x = 18.0 + shake_x
        ex = head_x + 5.0
        ey = head_y - 3.0

        if pet.state == STATE_WALK and pet.reaction is None and not pet.blink and not sleeping:
            ex += 0.6 * math.sin(pet.leg_phase)
        elif not sleeping and pet.reaction is None:
            ex += pet.hover_x * 1.1
            ey += pet.hover_y * 0.7

        cr.save()
        if sleeping or pet.action == "yawn":
            cr.set_source_rgb(*EYE_DARK)
            cr.set_line_width(1.45)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_path()
            cr.move_to(ex - 3.0, ey)
            cr.curve_to(ex - 1.8, ey + 1.6, ex + 1.8, ey + 1.6, ex + 3.0, ey)
            cr.stroke()
        elif pet.reaction in ("happy", "head_tickled") or pet.action in ("eat", "dance"):
            cr.set_source_rgb(*EYE_DARK)
            cr.set_line_width(1.6)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_path()
            cr.move_to(ex - 3.1, ey + 1.2)
            cr.curve_to(ex - 1.6, ey - 2.2, ex + 1.6, ey - 2.2, ex + 3.1, ey + 1.2)
            cr.stroke()
        elif pet.blink:
            cr.set_source_rgb(*EYE_DARK)
            cr.set_line_width(1.55)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_path()
            cr.move_to(ex - 3.0, ey)
            cr.curve_to(ex - 1.5, ey + 1.1, ex + 1.5, ey + 1.1, ex + 3.0, ey)
            cr.stroke()
        else:
            if pet.reaction == "surprise":
                eye_r, hl_r = 4.6, 1.35
            elif pet.mood == MOOD_HAPPY:
                eye_r, hl_r = 3.2, 1.1
            else:
                eye_r, hl_r = 2.85, 0.95

            cr.set_source_rgb(*EYE_DARK)
            cr.new_path()
            cr.arc(ex, ey, eye_r, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.96)
            cr.new_path()
            cr.arc(ex - hl_r, ey - hl_r, hl_r, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.65)
            cr.new_path()
            cr.arc(ex + hl_r * 0.9, ey + hl_r * 0.7, hl_r * 0.42, 0, 2 * math.pi)
            cr.fill()

            if pet.mood == MOOD_SLEEPY and pet.reaction is None:
                cr.set_source_rgb(*pal.skin)
                cr.new_path()
                cr.arc(ex, ey - 0.6, eye_r + 0.4, math.pi, 2 * math.pi)
                cr.close_path()
                cr.fill()

            # Smooth gradual eyelid closure during blink/sleep/wake transitions
            if pet.eyelid_close > 0.05:
                lid = max(0.0, min(1.0, pet.eyelid_close))
                cr.set_source_rgb(*pal.skin)
                cr.new_path()
                cr.rectangle(ex - eye_r - 0.8, ey - eye_r - 0.8, (eye_r + 0.8) * 2, (eye_r * 2 + 1.6) * lid)
                cr.fill()
                cr.set_source_rgb(*EYE_DARK)
                cr.set_line_width(1.25)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                lid_y = (ey - eye_r) + (eye_r * 2) * lid
                cr.new_path()
                cr.move_to(ex - 2.9, lid_y)
                cr.curve_to(ex - 1.2, lid_y + 1.1 * lid, ex + 1.2, lid_y + 1.1 * lid, ex + 2.9, lid_y)
                cr.stroke()
        cr.restore()

        # Soft cheek blush (cheeks puff gently while chewing!)
        chew_puff = 0.8 * abs(math.sin(pet.frame * 0.4)) if pet.action == "eat" else 0.0
        blush_alpha = 0.68 if pet.reaction == "happy" else (0.55 if pet.reaction == "surprise" else 0.42)
        blush_r = (4.0 if pet.reaction == "happy" else 3.3) + chew_puff
        cr.save()
        grad = cairo.RadialGradient(head_x + 8, head_y + 6.5, 0, head_x + 8, head_y + 6.5, blush_r)
        grad.add_color_stop_rgba(0.0, pal.blush[0], pal.blush[1], pal.blush[2], blush_alpha)
        grad.add_color_stop_rgba(1.0, pal.blush[0], pal.blush[1], pal.blush[2], 0.0)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(head_x + 8, head_y + 6.5, blush_r, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        # Small ivory tusk
        cr.save()
        cr.set_source_rgb(*TUSK)
        cr.new_path()
        cr.move_to(head_x + 12, head_y + 8)
        cr.curve_to(head_x + 17, head_y + 10, head_x + 16, head_y + 15, head_x + 13, head_y + 16)
        cr.curve_to(head_x + 14, head_y + 12, head_x + 13, head_y + 10, head_x + 12, head_y + 8)
        cr.close_path()
        cr.fill()
        cr.restore()

        # Mouth
        cr.save()
        cr.set_source_rgb(*MOUTH_COLOR)
        cr.set_line_width(1.35)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path()
        if sleeping:
            cr.move_to(head_x + 6.5, head_y + 12.2)
            cr.curve_to(head_x + 8, head_y + 13.4, head_x + 10, head_y + 13.4, head_x + 11.2, head_y + 12.2)
            cr.stroke()
        elif pet.action == "yawn":
            cr.set_source_rgb(0.45, 0.18, 0.22)
            cr.arc(head_x + 8.5, head_y + 11.5, 4.4, 0, 2 * math.pi)
            cr.fill()
        elif pet.action == "eat":
            r = 2.8 + 0.9 * abs(math.sin(pet.frame * 0.4))
            cr.arc(head_x + 8, head_y + 12, r, 0, math.pi)
            cr.stroke()
        elif pet.action in ("trumpet", "bubbles"):
            cr.arc(head_x + 8, head_y + 12, 3.2, 0, math.pi)
            cr.stroke()
        elif pet.reaction == "happy" or pet.action == "dance":
            cr.arc(head_x + 8, head_y + 11.5, 4.3, 0, math.pi)
            cr.stroke()
        elif pet.reaction == "surprise":
            cr.arc(head_x + 8, head_y + 12, 3.4, 0, 2 * math.pi)
            cr.fill()
        elif pet.reaction == "trunk_tickled":
            cr.arc(head_x + 8, head_y + 12, 2.8, 0, 2 * math.pi)
            cr.fill()
        elif pet.reaction in ("head_tickled", "body_tickled"):
            cr.arc(head_x + 8, head_y + 12, 3.0, 0, math.pi)
            cr.stroke()
        else:
            cr.move_to(head_x + 6, head_y + 12)
            cr.curve_to(head_x + 8, head_y + 14.2, head_x + 10, head_y + 14.2, head_x + 12, head_y + 12)
            cr.stroke()
        cr.restore()

    def _ambient_tint(self, period: str) -> tuple[float, float, float, float] | None:
        if period == TIME_MORNING:
            return (1.0, 0.86, 0.62, 0.14)
        if period == TIME_EVENING:
            return (1.0, 0.68, 0.42, 0.16)
        if period == TIME_NIGHT:
            return (0.58, 0.72, 0.98, 0.16)
        if period == TIME_DAY:
            return None
        return None

    def _draw_goal_aura(
        self, cr: cairo.Context, cx: float, cy: float, scale: float, frame: int
    ) -> None:
        pulse = 0.72 + 0.28 * math.sin(frame * 0.08)
        cr.save()
        grad = cairo.RadialGradient(cx, cy, 10.0 * scale, cx, cy, 56.0 * scale)
        grad.add_color_stop_rgba(0.0, 1.0, 0.88, 0.40, 0.22 * pulse)
        grad.add_color_stop_rgba(0.6, 1.0, 0.82, 0.30, 0.08 * pulse)
        grad.add_color_stop_rgba(1.0, 1.0, 0.82, 0.30, 0.0)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(cx, cy, 56.0 * scale, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

    def _draw_anklet_bells(self, cr: cairo.Context, ax: float, ay: float, swing: float) -> None:
        """Delicate gold gajjelu anklet band with tiny swinging bells."""
        cr.save()
        cr.set_source_rgb(0.92, 0.72, 0.18)
        cr.set_line_width(1.35)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path()
        cr.move_to(ax - 4.3, ay)
        cr.curve_to(ax - 1.5, ay + 1.0, ax + 1.5, ay + 1.0, ax + 4.3, ay)
        cr.stroke()
        jiggle = swing * 0.22
        for bx in (-2.6, 0.0, 2.6):
            cr.set_source_rgb(0.99, 0.84, 0.26)
            cr.new_path()
            cr.arc(ax + bx + jiggle, ay + 1.45, 1.15, 0, 2 * math.pi)
            cr.fill_preserve()
            cr.set_source_rgba(0.55, 0.36, 0.05, 0.55)
            cr.set_line_width(0.45)
            cr.stroke()
        cr.restore()

    def _draw_neck_garland(self, cr: cairo.Context, head_x: float, neck_y: float) -> None:
        """Dainty marigold & jasmine temple garland draped lightly across the neck."""
        cr.save()
        pts = [
            (head_x - 13.5, neck_y - 1.5),
            (head_x - 9.2, neck_y + 1.8),
            (head_x - 4.2, neck_y + 3.8),
            (head_x + 1.0, neck_y + 4.3),
            (head_x + 6.0, neck_y + 3.0),
            (head_x + 10.2, neck_y + 0.5),
        ]
        # Subtle cord
        cr.set_source_rgba(0.65, 0.42, 0.08, 0.45)
        cr.set_line_width(0.9)
        cr.new_path()
        cr.move_to(*pts[0])
        for px, py in pts[1:]:
            cr.line_to(px, py)
        cr.stroke()
        for idx, (px, py) in enumerate(pts):
            is_marigold = idx % 2 == 0
            cr.set_source_rgb(*(0.99, 0.58, 0.12) if is_marigold else (0.99, 0.98, 0.93))
            r = 2.15 if is_marigold else 1.65
            cr.new_path()
            cr.arc(px, py, r, 0, 2 * math.pi)
            cr.fill_preserve()
            cr.set_source_rgba(0.55, 0.28, 0.04, 0.32)
            cr.set_line_width(0.4)
            cr.stroke()
        cr.restore()

    def _draw_ear_marks(self, cr: cairo.Context) -> None:
        """Delicate white-and-red temple bindu dots following the outer ear rim."""
        cr.save()
        for x, y, rw, rr in (
            (-19.2, -3.5, 1.55, 0.62),
            (-19.8, 4.5, 1.75, 0.70),
            (-16.2, 12.2, 1.65, 0.66),
            (-10.0, 18.2, 1.45, 0.56),
        ):
            cr.set_source_rgba(0.99, 0.99, 0.96, 0.90)
            cr.new_path()
            cr.arc(x, y, rw, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(0.84, 0.12, 0.14)
            cr.new_path()
            cr.arc(x, y, rr, 0, 2 * math.pi)
            cr.fill()
        cr.restore()

    def _draw_body_marks(
        self,
        cr: cairo.Context,
        cx: float,
        cy: float,
        scale: float = 0.95,
    ) -> None:
        """Subtle temple Tripundra + red bindu framed by graceful dots on the flank."""
        cr.save()
        cr.translate(cx, cy)
        cr.scale(scale, scale)

        # Gentle scalloped white arch over the flank mark
        cr.set_source_rgba(0.99, 0.99, 0.96, 0.80)
        cr.set_line_width(1.1)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path()
        cr.arc(0.0, 2.0, 10.5, math.pi * 1.15, math.pi * 1.85)
        cr.stroke()

        # Tiny white/red dots framing the arch
        for ang in (math.pi * 1.18, math.pi * 1.38, math.pi * 1.50, math.pi * 1.62, math.pi * 1.82):
            dx = math.cos(ang) * 10.5
            dy = 2.0 + math.sin(ang) * 10.5
            cr.set_source_rgba(0.99, 0.99, 0.96, 0.92)
            cr.new_path()
            cr.arc(dx, dy, 1.35 if abs(ang - math.pi * 1.5) < 0.05 else 1.0, 0, 2 * math.pi)
            cr.fill()
            if abs(ang - math.pi * 1.5) < 0.05:
                cr.set_source_rgb(0.84, 0.12, 0.14)
                cr.new_path()
                cr.arc(dx, dy, 0.55, 0, 2 * math.pi)
                cr.fill()

        # Three soft horizontal white vibhuti stripes
        cr.set_source_rgba(0.99, 0.99, 0.96, 0.90)
        cr.set_line_width(1.7)
        for dy, half_w in ((-1.8, 6.2), (0.9, 5.9), (3.6, 5.2)):
            cr.new_path()
            cr.move_to(-half_w, dy)
            cr.curve_to(-half_w * 0.35, dy - 0.6, half_w * 0.35, dy - 0.6, half_w, dy)
            cr.stroke()

        # Center red kumkum bindu
        cr.set_source_rgb(0.84, 0.12, 0.14)
        cr.new_path()
        cr.arc(0.0, 0.55, 1.35, 0, 2 * math.pi)
        cr.fill()

        # Small trailing dot below
        cr.set_source_rgba(0.99, 0.99, 0.96, 0.92)
        cr.new_path()
        cr.arc(0.0, 6.9, 1.45, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(0.84, 0.12, 0.14)
        cr.new_path()
        cr.arc(0.0, 6.9, 0.60, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

    def _draw_tapered_trunk_marks(
        self,
        cr: cairo.Context,
        p0: tuple[float, float],
        p1: tuple[float, float],
        p2: tuple[float, float],
    ) -> None:
        """Draw delicate white & red temple dots along the trunk's Bezier centerline."""
        cr.save()
        for t, r_white, r_red in ((0.36, 1.75, 0.68), (0.56, 1.48, 0.58), (0.74, 1.22, 0.48)):
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            cr.set_source_rgba(0.99, 0.99, 0.96, 0.90)
            cr.new_path()
            cr.arc(x, y, r_white, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(0.84, 0.12, 0.14)
            cr.new_path()
            cr.arc(x, y, r_red, 0, 2 * math.pi)
            cr.fill()
        cr.restore()

    def _draw_brow_tripundra(
        self,
        cr: cairo.Context,
        cx: float,
        cy: float,
        scale: float = 0.78,
    ) -> None:
        """Draw 3 soft white horizontal vibhuti lines + center red bindu below the Namam."""
        cr.save()
        cr.translate(cx, cy)
        cr.scale(scale, scale)

        # Tiny dot right beneath the Namam base stem
        cr.set_source_rgba(0.99, 0.99, 0.96, 0.94)
        cr.new_path()
        cr.arc(0.0, -2.5, 1.35, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(0.84, 0.12, 0.14)
        cr.new_path()
        cr.arc(0.0, -2.5, 0.55, 0, 2 * math.pi)
        cr.fill()

        # Three traditional horizontal white vibhuti stripes
        cr.set_source_rgba(0.99, 0.99, 0.96, 0.92)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(1.65)
        for dy, half_w in ((0.6, 4.6), (2.7, 4.4), (4.8, 3.9)):
            cr.new_path()
            cr.move_to(-half_w, dy)
            cr.curve_to(-half_w * 0.35, dy - 0.55, half_w * 0.35, dy - 0.55, half_w, dy)
            cr.stroke()

        # Auspicious red kumkum bindu centered on the middle stripe
        cr.set_source_rgb(0.84, 0.12, 0.14)
        cr.new_path()
        cr.arc(0.0, 2.35, 1.2, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

    def _draw_tilakam(
        self,
        cr: cairo.Context,
        cx: float,
        cy: float,
        scale: float = 0.90,
        rot_deg: float = 0.0,
    ) -> None:
        """Draw Sri Venkateswara Swamy tilakam (Thiruman + Srichurnam) on forehead."""
        cr.save()
        cr.translate(cx, cy)
        cr.rotate(math.radians(rot_deg))
        cr.scale(scale, scale)

        # Graceful white U-shaped Thiruman with traditional base stem
        cr.set_source_rgba(0.99, 0.99, 0.97, 0.98)
        cr.new_path()
        cr.move_to(-3.6, -5.2)
        cr.curve_to(-3.9, -0.5, -3.1, 3.0, -0.9, 3.6)
        cr.line_to(-0.9, 4.9)
        cr.line_to(0.9, 4.9)
        cr.line_to(0.9, 3.6)
        cr.curve_to(3.1, 3.0, 3.9, -0.5, 3.6, -5.2)
        cr.line_to(2.0, -5.2)
        cr.curve_to(2.1, -0.8, 1.5, 1.7, 0.0, 2.0)
        cr.curve_to(-1.5, 1.7, -2.1, -0.8, -2.0, -5.2)
        cr.close_path()
        cr.fill_preserve()
        cr.set_source_rgba(0.28, 0.28, 0.32, 0.36)
        cr.set_line_width(0.38)
        cr.stroke()

        # Auspicious vermilion/kumkum center Srichurnam
        cr.set_source_rgb(0.84, 0.10, 0.12)
        cr.new_path()
        cr.move_to(0.0, -5.6)
        cr.curve_to(0.95, -3.0, 0.85, 0.4, 0.55, 1.65)
        cr.curve_to(0.25, 2.05, -0.25, 2.05, -0.55, 1.65)
        cr.curve_to(-0.85, 0.4, -0.95, -3.0, 0.0, -5.6)
        cr.close_path()
        cr.fill()
        cr.restore()

    # ------------------------------------------------------------------
    # Outfits & accessories
    # ------------------------------------------------------------------
    def _draw_outfit(
        self,
        cr: cairo.Context,
        outfit: str,
        head_x: float,
        head_y: float,
        sleeping: bool,
    ) -> None:
        if outfit == "none":
            return
        cr.save()
        if outfit == "flower":
            # Cute daisy crown across forehead
            for ox, oy, pcol in ((-4, -14.5, (1.0, 0.98, 0.94)), (4, -16.0, (1.0, 0.85, 0.90)), (11, -13.5, (1.0, 0.96, 0.72))):
                fx, fy = head_x + ox, head_y + oy
                cr.set_source_rgb(*pcol)
                for a in range(5):
                    ang = a * (2 * math.pi / 5)
                    cr.new_path()
                    cr.arc(fx + math.cos(ang) * 2.5, fy + math.sin(ang) * 2.5, 1.8, 0, 2 * math.pi)
                    cr.fill()
                cr.set_source_rgb(0.98, 0.76, 0.16)
                cr.new_path()
                cr.arc(fx, fy, 1.5, 0, 2 * math.pi)
                cr.fill()
        elif outfit == "sunglasses":
            gx, gy = head_x + 5.0, head_y - 3.0
            cr.set_source_rgb(0.10, 0.12, 0.16)
            _rounded_rect_path(cr, gx - 5.8, gy - 3.8, 11.6, 7.2, 2.5)
            cr.fill()
            cr.set_line_width(1.6)
            cr.new_path()
            cr.move_to(gx - 5.6, gy - 1.2)
            cr.line_to(head_x - 10.0, gy - 3.0)
            cr.stroke()
            cr.set_source_rgba(1, 1, 1, 0.35)
            cr.new_path()
            cr.move_to(gx - 3.5, gy - 2.4)
            cr.line_to(gx - 0.5, gy - 2.4)
            cr.line_to(gx - 2.8, gy + 1.8)
            cr.close_path()
            cr.fill()
        elif outfit == "glasses":
            gx, gy = head_x + 5.0, head_y - 3.0
            cr.set_source_rgba(0.88, 0.96, 1.0, 0.25)
            cr.new_path()
            cr.arc(gx, gy, 4.9, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(0.32, 0.24, 0.16)
            cr.set_line_width(1.3)
            cr.new_path()
            cr.arc(gx, gy, 4.9, 0, 2 * math.pi)
            cr.stroke()
            cr.new_path()
            cr.move_to(gx - 4.9, gy - 0.4)
            cr.line_to(head_x - 9.0, gy - 2.2)
            cr.stroke()
        elif outfit == "bow":
            bx, by = head_x - 7.5, head_y - 14.5
            cr.set_source_rgb(0.95, 0.36, 0.52)
            for sx in (-1, 1):
                cr.new_path()
                cr.move_to(bx, by)
                cr.curve_to(bx + sx * 8.0, by - 6.8, bx + sx * 9.0, by + 5.5, bx, by + 1.5)
                cr.close_path()
                cr.fill()
            cr.set_source_rgb(0.99, 0.78, 0.84)
            cr.new_path()
            cr.arc(bx, by + 0.6, 2.3, 0, 2 * math.pi)
            cr.fill()
        elif outfit == "scarf":
            sy = head_y + 16.0
            cr.set_source_rgb(0.86, 0.24, 0.30)
            _rounded_rect_path(cr, head_x - 16.0, sy, 26.0, 6.2, 3.0)
            cr.fill()
            cr.set_source_rgb(0.99, 0.94, 0.88)
            for ox in (-9.0, 0.0):
                cr.rectangle(head_x + ox, sy + 1.0, 2.6, 4.2)
                cr.fill()
            cr.set_source_rgb(0.86, 0.24, 0.30)
            _rounded_rect_path(cr, head_x - 11.0, sy + 4.5, 5.2, 11.0, 2.0)
            cr.fill()
        elif outfit == "leaf":
            lx, ly = head_x + 1.0, head_y - 16.5
            cr.set_source_rgb(0.28, 0.56, 0.22)
            cr.set_line_width(1.6)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_path()
            cr.move_to(lx, ly + 1.0)
            cr.line_to(lx, ly - 5.5)
            cr.stroke()
            cr.set_source_rgb(0.32, 0.76, 0.34)
            for sx in (-1, 1):
                cr.save()
                cr.translate(lx + sx * 4.5, ly - 6.0)
                cr.rotate(math.radians(sx * -28))
                cr.scale(1.3, 0.7)
                cr.new_path()
                cr.arc(0, 0, 4.0, 0, 2 * math.pi)
                cr.fill()
                cr.restore()
        elif outfit == "nettipattam":
            # Lv 4: Kerala/South Indian golden temple forehead ornament
            nx, ny = head_x + 8.8, head_y - 9.0
            cr.set_source_rgb(0.95, 0.76, 0.16)
            cr.new_path()
            cr.move_to(nx - 6.0, ny - 5.5)
            cr.curve_to(nx + 1.0, ny - 9.5, nx + 7.5, ny - 4.0, nx + 6.5, ny + 4.0)
            cr.curve_to(nx + 4.5, ny + 8.5, nx - 1.0, ny + 7.5, nx - 5.5, ny + 2.0)
            cr.close_path()
            cr.fill_preserve()
            cr.set_source_rgb(0.70, 0.46, 0.08)
            cr.set_line_width(0.8)
            cr.stroke()
            cr.set_source_rgb(0.88, 0.18, 0.22)
            cr.new_path()
            cr.arc(nx + 1.5, ny - 0.5, 2.0, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(1.0, 0.94, 0.52)
            for bx, by in ((-2.5, -3.5), (1.5, -5.0), (4.8, -2.0), (4.2, 2.5), (0.5, 4.2)):
                cr.new_path()
                cr.arc(nx + bx, ny + by, 1.0, 0, 2 * math.pi)
                cr.fill()
        elif outfit == "bell":
            # Lv 5: Golden temple neck bell on crimson cord
            sy = head_y + 16.5
            cr.set_source_rgb(0.80, 0.16, 0.20)
            cr.set_line_width(2.0)
            cr.new_path()
            cr.move_to(head_x - 13.0, sy - 1.0)
            cr.curve_to(head_x - 3.0, sy + 5.0, head_x + 5.0, sy + 4.5, head_x + 11.0, sy + 0.5)
            cr.stroke()
            bx, by = head_x + 3.5, sy + 6.5
            cr.set_source_rgb(0.96, 0.78, 0.18)
            cr.new_path()
            cr.move_to(bx - 3.6, by + 2.8)
            cr.curve_to(bx - 3.8, by - 3.0, bx + 3.8, by - 3.0, bx + 3.6, by + 2.8)
            cr.close_path()
            cr.fill_preserve()
            cr.set_source_rgb(0.68, 0.45, 0.06)
            cr.set_line_width(0.8)
            cr.stroke()
            cr.set_source_rgb(0.45, 0.28, 0.06)
            cr.new_path()
            cr.arc(bx, by + 3.3, 1.3, 0, 2 * math.pi)
            cr.fill()
        elif outfit == "saddle":
            # Lv 6: Embroidered crimson & gold festive cloth across back
            cx, cy = head_x - 24.0, head_y + 14.0
            cr.set_source_rgb(0.80, 0.16, 0.24)
            _rounded_rect_path(cr, cx - 14.0, cy - 2.0, 24.0, 15.0, 4.0)
            cr.fill_preserve()
            cr.set_source_rgb(0.97, 0.78, 0.20)
            cr.set_line_width(1.6)
            cr.stroke()
            for tx in range(-11, 9, 4):
                cr.set_source_rgb(0.99, 0.84, 0.30)
                cr.new_path()
                cr.arc(cx + tx, cy + 13.5, 1.2, 0, 2 * math.pi)
                cr.fill()
        elif outfit == "lotus":
            # Lv 7: Sacred blooming pink lotus crown
            lx, ly = head_x + 2.0, head_y - 16.0
            for ang_deg, col in (
                (-55, (0.94, 0.48, 0.66)),
                (-28, (0.98, 0.62, 0.76)),
                (28, (0.98, 0.62, 0.76)),
                (55, (0.94, 0.48, 0.66)),
                (0, (1.0, 0.78, 0.86)),
            ):
                cr.save()
                cr.translate(lx, ly)
                cr.rotate(math.radians(ang_deg))
                cr.set_source_rgb(*col)
                cr.new_path()
                cr.move_to(0, 1.0)
                cr.curve_to(-4.2, -3.0, -3.2, -9.5, 0, -11.5)
                cr.curve_to(3.2, -9.5, 4.2, -3.0, 0, 1.0)
                cr.close_path()
                cr.fill()
                cr.restore()
            cr.set_source_rgb(1.0, 0.84, 0.22)
            cr.new_path()
            cr.arc(lx, ly - 1.2, 2.2, 0, 2 * math.pi)
            cr.fill()
        elif outfit == "halo":
            # Lv 8: Radiant temple prabhamandalam halo
            hx, hy = head_x + 1.0, head_y - 1.0
            cr.set_source_rgba(1.0, 0.86, 0.34, 0.24)
            cr.new_path()
            cr.arc(hx, hy, 22.5, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(0.99, 0.82, 0.24, 0.82)
            cr.set_line_width(2.0)
            cr.new_path()
            cr.arc(hx, hy, 22.5, 0, 2 * math.pi)
            cr.stroke()
            cr.set_line_width(1.2)
            for a in range(12):
                ang = a * (2 * math.pi / 12)
                cr.new_path()
                cr.move_to(hx + math.cos(ang) * 22.5, hy + math.sin(ang) * 22.5)
                cr.line_to(hx + math.cos(ang) * 25.8, hy + math.sin(ang) * 25.8)
                cr.stroke()
        elif outfit == "cape":
            # Lv 9: Flowing royal saffron-gold silk cape
            cx, cy = head_x - 10.0, head_y + 15.0
            cr.set_source_rgb(0.94, 0.50, 0.14)
            cr.new_path()
            cr.move_to(cx + 2.0, cy)
            cr.curve_to(cx - 18.0, cy - 2.0, cx - 34.0, cy + 4.0, cx - 36.0, cy + 16.0)
            cr.curve_to(cx - 22.0, cy + 18.0, cx - 10.0, cy + 12.0, cx - 2.0, cy + 5.0)
            cr.close_path()
            cr.fill_preserve()
            cr.set_source_rgb(1.0, 0.84, 0.24)
            cr.set_line_width(1.5)
            cr.stroke()
        elif outfit == "crown":
            # Lv 10: Jeweled golden temple mukutam crown
            kx, ky = head_x + 1.0, head_y - 15.5
            cr.set_source_rgb(0.98, 0.78, 0.16)
            cr.new_path()
            cr.move_to(kx - 9.0, ky + 3.0)
            cr.line_to(kx - 10.5, ky - 7.5)
            cr.line_to(kx - 4.5, ky - 2.5)
            cr.line_to(kx, ky - 11.5)
            cr.line_to(kx + 4.5, ky - 2.5)
            cr.line_to(kx + 10.5, ky - 7.5)
            cr.line_to(kx + 9.0, ky + 3.0)
            cr.close_path()
            cr.fill_preserve()
            cr.set_source_rgb(0.72, 0.48, 0.06)
            cr.set_line_width(0.9)
            cr.stroke()
            for gx, col in ((-5.5, (0.20, 0.78, 0.56)), (0.0, (0.92, 0.18, 0.26)), (5.5, (0.24, 0.62, 0.96))):
                cr.set_source_rgb(*col)
                cr.new_path()
                cr.arc(kx + gx, ky + 0.2, 1.5, 0, 2 * math.pi)
                cr.fill()
        cr.restore()

    def _draw_night_ambience(self, cr: cairo.Context, pet: PetState) -> None:
        """Soft glowing crescent moon and twinkling stars while sleeping at night."""
        twinkle = 0.55 + 0.45 * math.sin(pet.frame * 0.12)
        cr.save()
        if pet.facing_scale < 0:
            cr.scale(-1.0, 1.0)
        if pet.config.pet_style == "photo":
            # Float glowing crescent moon softly over the sleeping back, away from head Zzzs
            mx = 22.0 if pet.facing_scale < 0 else -22.0
            my = -34.0
        else:
            mx = -30.0 if pet.facing_scale < 0 else 30.0
            my = -42.0
        cr.push_group()
        cr.set_source_rgba(1.0, 0.93, 0.58, 0.88)
        cr.new_path()
        cr.arc(mx, my, 6.2, 0, 2 * math.pi)
        cr.fill()
        cr.set_operator(cairo.OPERATOR_DEST_OUT)
        cr.new_path()
        cr.arc(mx + 2.8, my - 1.6, 5.4, 0, 2 * math.pi)
        cr.fill()
        cr.pop_group_to_source()
        cr.paint()

        for ox, oy, r in ((-10.0, -4.0, 1.3), (10.0, -8.0, 1.1), (6.0, 8.0, 0.9)):
            cr.set_source_rgba(1.0, 0.96, 0.72, twinkle * 0.85)
            cr.new_path()
            cr.arc(mx + ox, my + oy, r, 0, 2 * math.pi)
            cr.fill()
        cr.restore()

    # ------------------------------------------------------------------
    # Foods, toy & particles
    # ------------------------------------------------------------------
    def _draw_food_if_eating(self, cr: cairo.Context, pet: PetState) -> None:
        if pet.action != "eat" or not pet.food_type:
            return
        progress = max(0.0, min(1.0, (FOOD_VISIBLE_TICKS - pet.food_ticks_left) / max(1, FOOD_VISIBLE_TICKS)))
        if pet.config.pet_style == "photo":
            # Reach from outstretched trunk tip (+56, +19) up straight into happy open smiling mouth (+30.5, -8.1)
            if progress < 0.30:
                t = progress / 0.30
                fx = 56.0 - t * 2.0
                fy = 19.0 - FOOD_BOUNCE_AMOUNT * math.sin(t * math.pi)
                food_scale = 1.05
            else:
                t = (progress - 0.30) / 0.70
                fx = 54.0 - t * 23.5
                fy = 18.0 - t * 26.0 - math.sin(t * math.pi) * 6.0
                food_scale = max(0.24, 1.05 - t * 0.80)
        elif progress < 0.35:
            t = progress / 0.35
            fx = 48.0
            fy = 20.0 - FOOD_BOUNCE_AMOUNT * math.sin(t * math.pi)
            food_scale = 1.0
        else:
            t = (progress - 0.35) / 0.65
            fx = 46.0 - t * 19.0
            fy = 18.0 - t * 13.0
            food_scale = max(0.28, 1.0 - t * 0.72)

        cr.save()
        cr.translate(fx, fy)
        cr.scale(food_scale, food_scale)
        self._draw_food(cr, pet.food_type, 0.0, 0.0)
        cr.restore()

    def _draw_food(self, cr: cairo.Context, food_type: str, x: float, y: float) -> None:
        cr.save()
        if food_type == "apple":
            _draw_shaded_ellipse(cr, x, y, 5.4, 5.0, (0.98, 0.42, 0.40), (0.86, 0.14, 0.14), (0.52, 0.06, 0.08))
            cr.set_source_rgb(0.42, 0.25, 0.12)
            cr.set_line_width(1.2)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_path()
            cr.move_to(x, y - 4.2)
            cr.line_to(x + 0.8, y - 7.5)
            cr.stroke()
            cr.save()
            cr.translate(x + 2.6, y - 5.6)
            cr.rotate(math.radians(-26))
            cr.scale(1.0, 0.55)
            cr.set_source_rgb(0.18, 0.62, 0.24)
            cr.new_path()
            cr.arc(0, 0, 3.0, 0, 2 * math.pi)
            cr.fill()
            cr.restore()
        elif food_type == "banana":
            cr.translate(x, y)
            cr.rotate(math.radians(-18))
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(5.6)
            cr.set_source_rgb(0.75, 0.54, 0.08)
            cr.new_path()
            cr.move_to(-7, 0)
            cr.curve_to(-3, 5, 3, 5, 8, -1)
            cr.stroke()
            cr.set_line_width(3.8)
            cr.set_source_rgb(0.98, 0.84, 0.16)
            cr.new_path()
            cr.move_to(-7, 0)
            cr.curve_to(-3, 5, 3, 5, 8, -1)
            cr.stroke()
            cr.set_source_rgb(0.32, 0.21, 0.08)
            for tx, ty in ((-8, 0), (9, -1)):
                cr.new_path()
                cr.arc(tx, ty, 1.35, 0, 2 * math.pi)
                cr.fill()
        elif food_type == "carrot":
            cr.translate(x, y)
            cr.rotate(math.radians(14))
            _shaded_fill(cr, 0, 0, 6, 8, (1.0, 0.62, 0.24), (0.95, 0.40, 0.06), (0.70, 0.22, 0.02))
            cr.new_path()
            cr.move_to(-3.5, -5)
            cr.curve_to(4, -5, 5, -1, 1, 6.5)
            cr.curve_to(0, 9.5, -2, 9.5, -4, 5.5)
            cr.curve_to(-6, 1, -6, -3, -3.5, -5)
            cr.close_path()
            cr.fill()
            cr.set_source_rgb(0.16, 0.58, 0.20)
            cr.set_line_width(2.0)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for dx, dy in ((-3.0, -5.0), (0.0, -6.0), (3.0, -5.0)):
                cr.new_path()
                cr.move_to(dx * 0.4, -5)
                cr.line_to(dx, -5 + dy)
                cr.stroke()
        elif food_type == "sugarcane":
            cr.translate(x, y)
            cr.rotate(math.radians(-28))
            _rounded_rect_path(cr, -8.5, -2.5, 17.0, 5.0, 2.2)
            cr.set_source_rgb(0.46, 0.74, 0.28)
            cr.fill_preserve()
            cr.set_source_rgb(0.24, 0.48, 0.14)
            cr.set_line_width(0.9)
            cr.stroke()
            cr.set_line_width(1.2)
            for node_x in (-3.0, 3.0):
                cr.new_path()
                cr.move_to(node_x, -2.6)
                cr.line_to(node_x, 2.6)
                cr.stroke()
            cr.set_source_rgb(0.84, 0.94, 0.62)
            cr.set_line_width(0.9)
            cr.new_path()
            cr.move_to(-7.0, -1.0)
            cr.line_to(7.0, -1.0)
            cr.stroke()
        elif food_type == "modak":
            cr.translate(x, y + 1.0)
            cr.set_source_rgb(0.99, 0.93, 0.78)
            cr.new_path()
            cr.move_to(0, -8.0)
            cr.curve_to(6.8, -2.0, 6.8, 5.0, 0, 5.2)
            cr.curve_to(-6.8, 5.0, -6.8, -2.0, 0, -8.0)
            cr.close_path()
            cr.fill_preserve()
            cr.set_source_rgb(0.78, 0.58, 0.28)
            cr.set_line_width(0.9)
            cr.stroke()
            cr.set_line_width(0.7)
            for px in (-2.6, 0.0, 2.6):
                cr.new_path()
                cr.move_to(0, -7.2)
                cr.curve_to(px * 0.8, -2.5, px * 1.3, 1.5, px * 1.2, 4.8)
                cr.stroke()
        elif food_type == "laddu":
            _draw_shaded_ellipse(
                cr, x, y, 5.8, 5.6, (1.0, 0.82, 0.26), (0.96, 0.60, 0.10), (0.76, 0.38, 0.04)
            )
            cr.set_source_rgb(0.28, 0.66, 0.24)
            for ox, oy in ((-1.8, -1.5), (1.8, 0.4), (0.2, 2.1)):
                cr.new_path()
                cr.arc(x + ox, y + oy, 0.9, 0, 2 * math.pi)
                cr.fill()
            cr.set_source_rgb(1.0, 0.95, 0.76)
            cr.new_path()
            cr.arc(x - 1.6, y - 2.0, 1.0, 0, 2 * math.pi)
            cr.fill()
        cr.restore()

    def _draw_toy(self, cr: cairo.Context, pet: PetState) -> None:
        if pet.toy is None:
            return
        tx = float(pet.toy["x"])
        ty = float(pet.toy["y"])
        ang = float(pet.toy["angle"])
        kind = str(pet.toy["kind"])

        cr.save()
        cr.translate(tx, ty)
        cr.rotate(ang)
        if kind == "ball":
            _draw_shaded_ellipse(cr, 0, 0, 6.0, 6.0, (1.0, 0.56, 0.58), (0.95, 0.24, 0.34), (0.64, 0.10, 0.18))
            cr.set_source_rgba(1.0, 0.96, 0.85, 0.9)
            cr.set_line_width(1.6)
            cr.new_path()
            cr.arc(0, 0, 5.2, -0.5, 0.9)
            cr.stroke()
            cr.set_source_rgba(0.99, 0.85, 0.22, 0.95)
            cr.new_path()
            cr.arc(0, 0, 2.0, 0, 2 * math.pi)
            cr.fill()
        else:
            # Cute peanut shell
            _draw_shaded_ellipse(cr, -2.5, 0, 4.0, 3.3, (0.92, 0.78, 0.56), (0.78, 0.60, 0.36), (0.54, 0.39, 0.20))
            _draw_shaded_ellipse(cr, 2.5, 0, 4.0, 3.3, (0.92, 0.78, 0.56), (0.78, 0.60, 0.36), (0.54, 0.39, 0.20))
        cr.restore()

    def _draw_droplets(self, cr: cairo.Context, pet: PetState) -> None:
        for d in pet.droplets:
            alpha = max(0.0, min(1.0, d["life"] / 28.0))
            r = d.get("r", 2.2)
            cr.save()
            cr.set_source_rgba(0.32, 0.68, 0.96, alpha * 0.88)
            cr.new_path()
            cr.arc(d["x"], d["y"], r, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, alpha * 0.7)
            cr.new_path()
            cr.arc(d["x"] - r * 0.3, d["y"] - r * 0.3, r * 0.32, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

    def _draw_soap_bubbles(self, cr: cairo.Context, pet: PetState) -> None:
        for b in pet.soap_bubbles:
            alpha = max(0.0, min(1.0, b["life"] / 52.0))
            r = b["r"]
            cr.save()
            cr.set_source_rgba(0.75, 0.90, 1.0, alpha * 0.28)
            cr.new_path()
            cr.arc(b["x"], b["y"], r, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(0.90, 0.95, 1.0, alpha * 0.85)
            cr.set_line_width(0.9)
            cr.new_path()
            cr.arc(b["x"], b["y"], r, 0, 2 * math.pi)
            cr.stroke()
            cr.set_source_rgba(1, 1, 1, alpha * 0.85)
            cr.new_path()
            cr.arc(b["x"] - r * 0.35, b["y"] - r * 0.35, r * 0.24, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

    def _draw_dust_puffs(self, cr: cairo.Context, pet: PetState) -> None:
        for p in pet.dust_puffs:
            alpha = max(0.0, min(1.0, p["life"] / 18.0)) * 0.28
            cr.save()
            cr.set_source_rgba(0.82, 0.84, 0.88, alpha)
            cr.new_path()
            cr.arc(p["x"], p["y"], p["r"], 0, 2 * math.pi)
            cr.fill()
            cr.restore()

    def _draw_notes(self, cr: cairo.Context, pet: PetState) -> None:
        cr.save()
        if pet.facing_scale < 0:
            cr.scale(-1.0, 1.0)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.0)
        for n in pet.notes:
            alpha = max(0.0, min(1.0, float(n["life"]) / 36.0))
            nx = -float(n["x"]) if pet.facing_scale < 0 else float(n["x"])
            cr.set_source_rgba(0.25, 0.55, 0.95, alpha * 0.95)
            cr.new_path()
            cr.move_to(nx, float(n["y"]))
            cr.show_text(str(n["glyph"]))
        cr.restore()

    def _draw_sleep_zs(self, cr: cairo.Context, pet: PetState) -> None:
        cr.save()
        if pet.facing_scale < 0:
            cr.scale(-1.0, 1.0)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        is_photo = pet.config.pet_style == "photo"
        for idx in range(3):
            phase = (pet.frame + idx * 28) % 84
            t = phase / 84.0
            alpha = (1.0 - t) * 0.90
            size = 6.5 + t * 5.0
            zx = (28.0 if is_photo else 20.0) + idx * 4.0 + math.sin(t * 4.0 + idx) * 2.2
            if pet.facing_scale < 0:
                zx = -zx
            zy = (-18.0 if is_photo else -30.0) - t * 22.0
            cr.set_font_size(size)
            cr.set_source_rgba(0.25, 0.35, 0.55, alpha * 0.65)
            cr.new_path()
            cr.move_to(zx + 0.6, zy + 0.6)
            cr.show_text("Z")
            cr.set_source_rgba(1.0, 1.0, 1.0, alpha)
            cr.new_path()
            cr.move_to(zx, zy)
            cr.show_text("Z")
        cr.restore()

    def _draw_hearts(self, cr: cairo.Context, pet: PetState) -> None:
        for h in pet.hearts:
            alpha = max(0.0, min(1.0, h["life"] / HEART_TICKS))
            hx, hy = h["x"], h["y"]
            cr.save()
            cr.set_source_rgba(0.96, 0.24, 0.36, alpha)
            cr.new_path()
            cr.move_to(hx, hy + 3)
            cr.curve_to(hx - 5, hy - 2, hx - 5, hy - 7, hx - 2, hy - 7)
            cr.curve_to(hx, hy - 7, hx, hy - 4, hx, hy - 3)
            cr.curve_to(hx, hy - 4, hx, hy - 7, hx + 3, hy - 7)
            cr.curve_to(hx + 6, hy - 7, hx + 5, hy - 2, hx, hy + 3)
            cr.close_path()
            cr.fill()
            cr.restore()

    def _draw_sparkles(self, cr: cairo.Context, pet: PetState) -> None:
        for s in pet.sparkles:
            alpha = max(0.0, min(1.0, s["life"] / SPARKLE_TICKS))
            sx, sy, sz = s["x"], s["y"], s["size"]
            cr.save()
            cr.set_source_rgba(1.0, 0.88, 0.30, alpha)
            cr.new_path()
            cr.move_to(sx, sy - sz)
            cr.line_to(sx + sz * 0.28, sy - sz * 0.28)
            cr.line_to(sx + sz, sy)
            cr.line_to(sx + sz * 0.28, sy + sz * 0.28)
            cr.line_to(sx, sy + sz)
            cr.line_to(sx - sz * 0.28, sy + sz * 0.28)
            cr.line_to(sx - sz, sy)
            cr.line_to(sx - sz * 0.28, sy - sz * 0.28)
            cr.close_path()
            cr.fill()
            cr.restore()

    def _draw_confetti(self, cr: cairo.Context, pet: PetState) -> None:
        for c in pet.confetti:
            alpha = max(0.0, min(1.0, float(c["life"]) / 45.0))
            col = c["color"]
            assert isinstance(col, tuple)
            cr.save()
            cr.translate(float(c["x"]), float(c["y"]))
            cr.rotate(float(c["angle"]))
            cr.set_source_rgba(col[0], col[1], col[2], alpha)
            cr.rectangle(-2.2, -1.1, 4.4, 2.2)
            cr.fill()
            cr.restore()

    def _draw_petals(self, cr: cairo.Context, pet: PetState) -> None:
        """Render drifting marigold-orange and jasmine-white temple petals."""
        for p in pet.petals:
            life = float(p["life"])
            alpha = max(0.0, min(1.0, life / 30.0)) * 0.92
            col = p["color"]
            assert isinstance(col, tuple)
            sz = float(p["size"])
            cr.save()
            cr.translate(float(p["x"]), float(p["y"]))
            cr.rotate(float(p["angle"]))
            cr.set_source_rgba(col[0], col[1], col[2], alpha)
            cr.new_path()
            cr.move_to(0.0, -sz)
            cr.curve_to(sz * 0.85, -sz * 0.25, sz * 0.65, sz * 0.9, 0.0, sz)
            cr.curve_to(-sz * 0.65, sz * 0.9, -sz * 0.85, -sz * 0.25, 0.0, -sz)
            cr.close_path()
            cr.fill()
            cr.restore()

    # ------------------------------------------------------------------
    # 20-20-20 eye-break countdown ring
    # ------------------------------------------------------------------
    def _draw_eye_break_ring(
        self, cr: cairo.Context, pet: PetState, cx: float, cy: float, scale: float
    ) -> None:
        total = max(1, pet.eye_break_total_ticks)
        left = max(0, pet.eye_break_ticks_left)
        frac = left / total
        secs_left = int(math.ceil(left / 25.0))
        radius = 48.0 * scale

        cr.save()
        cr.set_source_rgba(0.18, 0.78, 0.62, 0.18)
        cr.set_line_width(max(3.0, 2.4 * scale))
        cr.new_path()
        cr.arc(cx, cy + 4.0 * scale, radius, 0, 2 * math.pi)
        cr.stroke()

        cr.set_source_rgba(0.22, 0.88, 0.68, 0.85)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path()
        cr.arc(
            cx,
            cy + 4.0 * scale,
            radius,
            -math.pi / 2.0,
            -math.pi / 2.0 + frac * 2.0 * math.pi,
        )
        cr.stroke()

        label = f"{secs_left}s · 20ft"
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(max(9.5, 5.2 * scale))
        ext = cr.text_extents(label)
        pw = ext.width + 12.0
        ph = ext.height + 8.0
        px = cx - pw / 2.0
        py = cy + 4.0 * scale - radius - ph - 4.0
        if pet.y + py < pet.screen_y + 4.0:
            py = min(pet.geometry.win_h - ph - 4.0, cy + 4.0 * scale + radius + 4.0)
        py = max(4.0, py)
        _rounded_rect_path(cr, px, py, pw, ph, ph / 2.0)
        cr.set_source_rgba(0.08, 0.24, 0.22, 0.88)
        cr.fill()
        cr.set_source_rgb(0.84, 1.0, 0.94)
        cr.move_to(px + 6.0 - ext.x_bearing, py + (ph - ext.height) / 2.0 - ext.y_bearing)
        cr.show_text(label)
        cr.restore()

    # ------------------------------------------------------------------
    # Window-space UI overlays
    # ------------------------------------------------------------------
    def _draw_focus_pill(self, cr: cairo.Context, pet: PetState) -> Rect:
        geo = pet.geometry
        scale = geo.scale
        label = pet.focus.formatted_remaining()
        prog = pet.focus.progress()
        is_focus = pet.focus.is_focusing
        pulse = 0.65 + 0.35 * math.sin(pet.frame * 0.22)

        font_sz = max(10.0, 5.8 * scale)
        cr.save()
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_sz)
        ext = cr.text_extents(label)

        ring_r = max(5.5, 3.2 * scale)
        pad_x = 8.0 * (scale / 2.0)
        gap = 5.0 * (scale / 2.0)
        dot_gap = 6.0 * (scale / 2.0)
        bw = ring_r * 2 + gap + ext.width + dot_gap + pad_x * 2
        bh = max(ring_r * 2 + 8.0, ext.height + 10.0)
        bx = max(4.0, min(geo.win_w - bw - 4.0, geo.origin_x - bw / 2.0))
        by, _ = self._place_overlay_y(pet, bh, offset_above=38.0, offset_below=52.0)

        _rounded_rect_path(cr, bx, by, bw, bh, bh / 2.0)
        bg = (0.20, 0.24, 0.34, 0.95) if self.hovered_focus_pill else (0.12, 0.14, 0.20, 0.88)
        cr.set_source_rgba(*bg)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.45 if self.hovered_focus_pill else 0.25)
        cr.set_line_width(1.1)
        cr.stroke()

        rcx = bx + pad_x + ring_r
        rcy = by + bh / 2.0
        cr.set_source_rgba(1, 1, 1, 0.22)
        cr.set_line_width(2.0)
        cr.new_path()
        cr.arc(rcx, rcy, ring_r, 0, 2 * math.pi)
        cr.stroke()

        accent = (0.32, 0.72, 0.98) if is_focus else (0.28, 0.84, 0.56)
        cr.set_source_rgba(*accent, 0.98)
        cr.new_path()
        cr.arc(rcx, rcy, ring_r, -math.pi / 2.0, -math.pi / 2.0 + prog * 2 * math.pi)
        cr.stroke()

        cr.set_source_rgb(1, 1, 1)
        cr.new_path()
        cr.move_to(rcx + ring_r + gap - ext.x_bearing, by + (bh - ext.height) / 2.0 - ext.y_bearing)
        cr.show_text(label)

        # Pulsing live dot
        cr.set_source_rgba(*accent, pulse)
        cr.new_path()
        cr.arc(bx + bw - pad_x + 1.0, rcy, 2.2, 0, 2 * math.pi)
        cr.fill()
        cr.restore()
        return Rect(bx, by, bw, bh)

    def _draw_speech_bubble(self, cr: cairo.Context, pet: PetState, text: str) -> None:
        geo = pet.geometry
        scale = geo.scale
        font_size = max(10.0, 6.4 * scale)

        cr.save()
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_size)
        ext = cr.text_extents(text)
        pad_x = 8.0 * (scale / 2.0)
        pad_y = 5.0 * (scale / 2.0)
        bw = ext.width + pad_x * 2
        bh = ext.height + pad_y * 2
        bx = max(4.0, min(geo.win_w - bw - 4.0, geo.origin_x - bw / 2.0))
        by, placed_below = self._place_overlay_y(pet, bh, offset_above=38.0, offset_below=52.0)
        r = min(8.0, bh / 2.2)

        _rounded_rect_path(cr, bx + 1.2, by + 2.0, bw, bh, r)
        cr.set_source_rgba(0, 0, 0, 0.18)
        cr.fill()

        _rounded_rect_path(cr, bx, by, bw, bh, r)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        cr.fill_preserve()
        cr.set_source_rgba(0.25, 0.30, 0.38, 0.18)
        cr.set_line_width(1.0)
        cr.stroke()

        ptr_x = max(bx + r + 4.0, min(bx + bw - r - 4.0, geo.origin_x))
        cr.new_path()
        if placed_below:
            cr.move_to(ptr_x - 4.5, by + 0.5)
            cr.line_to(ptr_x, by - 5.5)
            cr.line_to(ptr_x + 4.5, by + 0.5)
        else:
            cr.move_to(ptr_x - 4.5, by + bh - 0.5)
            cr.line_to(ptr_x, by + bh + 5.5)
            cr.line_to(ptr_x + 4.5, by + bh - 0.5)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        cr.fill()

        cr.set_source_rgb(0.12, 0.14, 0.18)
        cr.new_path()
        cr.move_to(
            bx + (bw - ext.width) / 2.0 - ext.x_bearing,
            by + (bh - ext.height) / 2.0 - ext.y_bearing,
        )
        cr.show_text(text)
        cr.restore()

    def _draw_reminder_bubble(
        self,
        cr: cairo.Context,
        pet: PetState,
        layout: ReminderBubbleLayout,
    ) -> None:
        geo = pet.geometry
        scale = geo.scale
        b = layout.bubble_rect
        y_btn = layout.yes_rect
        s_btn = layout.snooze_rect
        r = 10.0 * (scale / 2.0)
        is_break = pet.reminders.prompt_kind == WaterReminderController.KIND_BREAK

        cr.save()
        _rounded_rect_path(cr, b.x + 1.5, b.y + 2.5, b.w, b.h, r)
        cr.set_source_rgba(0, 0, 0, 0.22)
        cr.fill()

        grad = cairo.LinearGradient(b.x, b.y, b.x, b.y + b.h)
        if is_break:
            grad.add_color_stop_rgba(0.0, 0.22, 0.68, 0.52, 0.96)
            grad.add_color_stop_rgba(1.0, 0.14, 0.52, 0.40, 0.96)
        else:
            grad.add_color_stop_rgba(0.0, 0.13, 0.58, 0.90, 0.96)
            grad.add_color_stop_rgba(1.0, 0.08, 0.44, 0.76, 0.96)
        _rounded_rect_path(cr, b.x, b.y, b.w, b.h, r)
        cr.set_source(grad)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.75)
        cr.set_line_width(1.1)
        cr.stroke()

        ptr_x = max(b.x + r + 4.0, min(b.x + b.w - r - 4.0, geo.origin_x))
        cr.new_path()
        if layout.placed_below:
            cr.move_to(ptr_x - 5.5, b.y + 0.5)
            cr.line_to(ptr_x, b.y - 6.0)
            cr.line_to(ptr_x + 5.5, b.y + 0.5)
            ptr_color = (0.22, 0.68, 0.52) if is_break else (0.13, 0.58, 0.90)
        else:
            cr.move_to(ptr_x - 5.5, b.y + b.h - 0.5)
            cr.line_to(ptr_x, b.y + b.h + 6.0)
            cr.line_to(ptr_x + 5.5, b.y + b.h - 0.5)
            ptr_color = (0.14, 0.52, 0.40) if is_break else (0.08, 0.44, 0.76)
        cr.close_path()
        cr.set_source_rgba(*ptr_color, 0.96)
        cr.fill()

        font_sz = max(10.0, 6.1 * scale)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_sz)
        text = pet.reminders.text
        ext = cr.text_extents(text)
        icon_space = font_sz * 1.15
        group_w = icon_space + ext.width
        start_x = b.x + (b.w - group_w) / 2.0
        ty = b.y + 6.0 * (scale / 2.0) - ext.y_bearing

        ix = start_x + font_sz * 0.36
        iy = ty - ext.height * 0.45
        ir = font_sz * 0.36
        cr.new_path()
        if is_break:
            # Tiny sparkle star vector icon
            cr.move_to(ix, iy - ir * 1.2)
            cr.line_to(ix + ir * 0.35, iy - ir * 0.35)
            cr.line_to(ix + ir * 1.2, iy)
            cr.line_to(ix + ir * 0.35, iy + ir * 0.35)
            cr.line_to(ix, iy + ir * 1.2)
            cr.line_to(ix - ir * 0.35, iy + ir * 0.35)
            cr.line_to(ix - ir * 1.2, iy)
            cr.line_to(ix - ir * 0.35, iy - ir * 0.35)
            cr.close_path()
            cr.set_source_rgba(1.0, 0.92, 0.52, 0.98)
        else:
            cr.move_to(ix, iy - ir * 1.35)
            cr.curve_to(ix + ir * 1.15, iy - ir * 0.15, ix + ir * 1.05, iy + ir * 1.05, ix, iy + ir * 1.05)
            cr.curve_to(ix - ir * 1.05, iy + ir * 1.05, ix - ir * 1.15, iy - ir * 0.15, ix, iy - ir * 1.35)
            cr.close_path()
            cr.set_source_rgba(0.68, 0.90, 1.0, 0.98)
        cr.fill()

        cr.set_source_rgb(1, 1, 1)
        cr.new_path()
        cr.move_to(start_x + icon_space - ext.x_bearing, ty)
        cr.show_text(text)

        yes_label = "Done \u2713" if is_break else "Drank \u2713"
        cr.set_font_size(max(9.0, 5.4 * scale))
        for rect, label, fill in (
            (y_btn, yes_label, (0.19, 0.76, 0.44, 0.98)),
            (s_btn, "Later", (1.0, 1.0, 1.0, 0.24)),
        ):
            _rounded_rect_path(cr, rect.x, rect.y, rect.w, rect.h, rect.h / 2.0)
            cr.set_source_rgba(*fill)
            cr.fill()
            b_ext = cr.text_extents(label)
            cr.set_source_rgb(1, 1, 1)
            cr.new_path()
            cr.move_to(
                rect.x + (rect.w - b_ext.width) / 2.0 - b_ext.x_bearing,
                rect.y + (rect.h - b_ext.height) / 2.0 - b_ext.y_bearing,
            )
            cr.show_text(label)
        cr.restore()

    def _draw_icon_badge(self, cr: cairo.Context, pet: PetState, action: str) -> None:
        """Draw a crisp circular badge with a vector icon (no Cairo emoji boxes)."""
        geo = pet.geometry
        scale = geo.scale
        radius = max(9.5, 6.4 * scale)
        cx = min(geo.win_w - radius - 4.0, geo.origin_x + 38.0 * scale)
        cy = max(radius + 4.0, geo.origin_y - 24.0 * scale)
        u = radius * 0.48

        cr.save()
        cr.set_source_rgba(0, 0, 0, 0.16)
        cr.new_path()
        cr.arc(cx + 1.0, cy + 1.5, radius, 0, 2 * math.pi)
        cr.fill()

        cr.set_source_rgba(1, 1, 1, 0.96)
        cr.new_path()
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(0.22, 0.26, 0.34, 0.25)
        cr.set_line_width(1.0)
        cr.stroke()

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)

        if action == "bubbles":
            for ox, oy, br in ((-u * 0.38, u * 0.22, u * 0.52), (u * 0.42, -u * 0.35, u * 0.38)):
                cr.set_source_rgba(0.42, 0.76, 0.98, 0.35)
                cr.new_path()
                cr.arc(cx + ox, cy + oy, br, 0, 2 * math.pi)
                cr.fill_preserve()
                cr.set_source_rgba(0.22, 0.58, 0.90, 0.95)
                cr.set_line_width(1.3)
                cr.stroke()
        elif action in ("dance", "trumpet"):
            cr.set_source_rgb(0.24, 0.52, 0.92)
            cr.new_path()
            cr.arc(cx - u * 0.35, cy + u * 0.45, u * 0.30, 0, 2 * math.pi)
            cr.arc(cx + u * 0.45, cy + u * 0.30, u * 0.30, 0, 2 * math.pi)
            cr.fill()
            cr.set_line_width(1.8)
            cr.new_path()
            cr.move_to(cx - u * 0.12, cy + u * 0.42)
            cr.line_to(cx - u * 0.12, cy - u * 0.52)
            cr.line_to(cx + u * 0.68, cy - u * 0.66)
            cr.line_to(cx + u * 0.68, cy + u * 0.28)
            cr.stroke()
        elif action == "spray":
            cr.set_source_rgb(0.18, 0.62, 0.92)
            cr.new_path()
            cr.move_to(cx, cy - u * 0.90)
            cr.curve_to(cx + u * 0.85, cy + u * 0.05, cx + u * 0.72, cy + u * 0.85, cx, cy + u * 0.85)
            cr.curve_to(cx - u * 0.72, cy + u * 0.85, cx - u * 0.85, cy + u * 0.05, cx, cy - u * 0.90)
            cr.close_path()
            cr.fill()
        elif action == "eat":
            cr.set_source_rgb(0.86, 0.16, 0.18)
            cr.new_path()
            cr.arc(cx, cy + u * 0.12, u * 0.62, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(0.20, 0.64, 0.26)
            cr.new_path()
            cr.arc(cx + u * 0.25, cy - u * 0.58, u * 0.26, 0, 2 * math.pi)
            cr.fill()
        elif action == "yawn":
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(radius * 0.92)
            cr.set_source_rgb(0.32, 0.42, 0.68)
            ext = cr.text_extents("Z")
            cr.new_path()
            cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy - ext.height / 2.0 - ext.y_bearing)
            cr.show_text("Z")
        else:
            # Cheerful sparkle/wave emblem
            cr.set_source_rgb(0.95, 0.68, 0.16)
            cr.new_path()
            cr.move_to(cx, cy - u * 0.9)
            cr.line_to(cx + u * 0.28, cy - u * 0.28)
            cr.line_to(cx + u * 0.9, cy)
            cr.line_to(cx + u * 0.28, cy + u * 0.28)
            cr.line_to(cx, cy + u * 0.9)
            cr.line_to(cx - u * 0.28, cy + u * 0.28)
            cr.line_to(cx - u * 0.9, cy)
            cr.line_to(cx - u * 0.28, cy - u * 0.28)
            cr.close_path()
            cr.fill()
        cr.restore()

    # ------------------------------------------------------------------
    # v5.0 UI/UX overlays (hover glow, quick bar, status card, undo, tour)
    # ------------------------------------------------------------------
    def _draw_hover_glow(
        self, cr: cairo.Context, part: str, alpha: float, is_photo: bool = False
    ) -> None:
        if is_photo:
            spots = {
                "head": (25.0, -10.0, 20.0),
                "ear": (6.0, -8.0, 18.0),
                "trunk": (40.0, 16.0, 16.0),
                "body": (-14.0, 8.0, 28.0),
                "tail": (-44.0, 18.0, 13.0),
                "foot": (-8.0, 41.0, 22.0),
            }
        else:
            spots = {
                "head": (18.0, -10.0, 21.0),
                "ear": (-8.0, -10.0, 22.0),
                "trunk": (36.0, 12.0, 15.0),
                "body": (-4.0, 21.0, 28.0),
                "tail": (-36.0, 24.0, 13.0),
                "foot": (2.0, 42.0, 18.0),
            }
        spot = spots.get(part)
        if spot is None:
            return
        cx, cy, r = spot
        cr.save()
        grad = cairo.RadialGradient(cx, cy, 2.0, cx, cy, r)
        grad.add_color_stop_rgba(0.0, 1.0, 0.98, 0.88, 0.26 * alpha)
        grad.add_color_stop_rgba(1.0, 1.0, 0.98, 0.88, 0.0)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

    def _draw_quick_bar(self, cr: cairo.Context, pet: PetState, layout: QuickBarLayout) -> None:
        a = max(0.0, min(1.0, pet.hover_alpha))
        b = layout.bar_rect
        r = b.h / 2.0

        cr.save()
        _rounded_rect_path(cr, b.x + 1.0, b.y + 2.0, b.w, b.h, r)
        cr.set_source_rgba(0, 0, 0, 0.24 * a)
        cr.fill()

        _rounded_rect_path(cr, b.x, b.y, b.w, b.h, r)
        cr.set_source_rgba(0.11, 0.13, 0.18, 0.90 * a)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.22 * a)
        cr.set_line_width(1.0)
        cr.stroke()

        for act, rect in layout.buttons.items():
            if pet.hovered_quick_btn == act:
                cr.set_source_rgba(1, 1, 1, 0.20 * a)
                cr.new_path()
                cr.arc(rect.x + rect.w / 2.0, rect.y + rect.h / 2.0, rect.w / 2.0, 0, 2 * math.pi)
                cr.fill()
            self._draw_quick_icon(cr, act, rect.x + rect.w / 2.0, rect.y + rect.h / 2.0, rect.w * 0.30, a)
        cr.restore()

    def _draw_quick_icon(
        self, cr: cairo.Context, act: str, cx: float, cy: float, u: float, a: float
    ) -> None:
        cr.save()
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        if act == "feed":
            cr.set_source_rgba(0.96, 0.34, 0.34, a)
            cr.new_path()
            cr.arc(cx, cy + u * 0.15, u * 0.85, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(0.32, 0.80, 0.40, a)
            cr.new_path()
            cr.arc(cx + u * 0.35, cy - u * 0.80, u * 0.35, 0, 2 * math.pi)
            cr.fill()
        elif act == "fetch":
            cr.set_source_rgba(0.98, 0.72, 0.24, a)
            cr.new_path()
            cr.arc(cx, cy, u * 0.90, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.75 * a)
            cr.set_line_width(1.2)
            cr.new_path()
            cr.arc(cx, cy, u * 0.75, -0.5, 0.9)
            cr.stroke()
        elif act == "water":
            cr.set_source_rgba(0.36, 0.78, 0.99, a)
            cr.new_path()
            cr.move_to(cx, cy - u * 1.05)
            cr.curve_to(cx + u * 0.95, cy + u * 0.05, cx + u * 0.85, cy + u * 0.95, cx, cy + u * 0.95)
            cr.curve_to(cx - u * 0.85, cy + u * 0.95, cx - u * 0.95, cy + u * 0.05, cx, cy - u * 1.05)
            cr.close_path()
            cr.fill()
        elif act == "focus":
            cr.set_source_rgba(0.45, 0.88, 0.62, a)
            cr.set_line_width(1.5)
            cr.new_path()
            cr.arc(cx, cy, u * 0.86, 0, 2 * math.pi)
            cr.stroke()
            cr.new_path()
            cr.move_to(cx, cy - u * 0.45)
            cr.line_to(cx, cy)
            cr.line_to(cx + u * 0.35, cy + u * 0.22)
            cr.stroke()
        elif act == "sleep":
            cr.set_source_rgba(0.98, 0.90, 0.56, a)
            cr.push_group()
            cr.new_path()
            cr.arc(cx, cy, u * 0.86, 0, 2 * math.pi)
            cr.fill()
            cr.set_operator(cairo.OPERATOR_DEST_OUT)
            cr.new_path()
            cr.arc(cx + u * 0.42, cy - u * 0.26, u * 0.72, 0, 2 * math.pi)
            cr.fill()
            cr.pop_group_to_source()
            cr.paint()
        elif act == "prefs":
            cr.set_source_rgba(0.84, 0.87, 0.92, a)
            cr.set_line_width(1.4)
            cr.new_path()
            cr.arc(cx, cy, u * 0.52, 0, 2 * math.pi)
            cr.stroke()
            for i in range(6):
                ang = i * math.pi / 3.0
                cr.new_path()
                cr.move_to(cx + math.cos(ang) * u * 0.62, cy + math.sin(ang) * u * 0.62)
                cr.line_to(cx + math.cos(ang) * u * 0.98, cy + math.sin(ang) * u * 0.98)
                cr.stroke()
        cr.restore()

    def _draw_status_micro_pill(self, cr: cairo.Context, pet: PetState, bar_rect: Rect) -> None:
        a = max(0.0, min(1.0, pet.hover_alpha))
        lv = pet.config.pet_level()
        text = f"Lv.{lv} · {pet.reminders.progress_label()}"
        if pet.focus.active:
            text += f" · {pet.focus.formatted_remaining()}"
        font_sz = max(8.5, 4.7 * pet.geometry.scale)

        cr.save()
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_sz)
        ext = cr.text_extents(text)
        pw = ext.width + 12.0
        ph = ext.height + 7.0
        px = max(4.0, min(pet.geometry.win_w - pw - 4.0, pet.geometry.origin_x - pw / 2.0))
        py = bar_rect.y + bar_rect.h + 4.0
        _rounded_rect_path(cr, px, py, pw, ph, ph / 2.0)
        cr.set_source_rgba(0.11, 0.13, 0.18, 0.78 * a)
        cr.fill()
        cr.set_source_rgba(0.95, 0.97, 1.0, 0.94 * a)
        cr.new_path()
        cr.move_to(px + (pw - ext.width) / 2.0 - ext.x_bearing, py + (ph - ext.height) / 2.0 - ext.y_bearing)
        cr.show_text(text)
        cr.restore()

    def _draw_undo_pill(self, cr: cairo.Context, pet: PetState) -> ActionPillLayout:
        geo = pet.geometry
        scale = geo.scale
        msg = f"Logged {pet.config.water_count_today}/{pet.config.daily_water_goal}"
        btn_lbl = "Undo"
        font_sz = max(9.5, 5.5 * scale)

        cr.save()
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_sz)
        m_ext = cr.text_extents(msg)
        b_ext = cr.text_extents(btn_lbl)
        btn_w = b_ext.width + 12.0
        btn_h = max(17.0, 9.2 * scale)
        pw = m_ext.width + 10.0 + btn_w + 14.0
        ph = btn_h + 10.0
        px = max(4.0, min(geo.win_w - pw - 4.0, geo.origin_x - pw / 2.0))
        py, _ = self._place_overlay_y(pet, ph, offset_above=40.5, offset_below=52.0)

        _rounded_rect_path(cr, px, py, pw, ph, ph / 2.0)
        cr.set_source_rgba(0.12, 0.16, 0.22, 0.93)
        cr.fill_preserve()
        cr.set_source_rgba(0.24, 0.78, 0.50, 0.75)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.set_source_rgb(1, 1, 1)
        cr.new_path()
        cr.move_to(px + 9.0 - m_ext.x_bearing, py + (ph - m_ext.height) / 2.0 - m_ext.y_bearing)
        cr.show_text(msg)

        btn_rect = Rect(px + pw - btn_w - 5.0, py + (ph - btn_h) / 2.0, btn_w, btn_h)
        _rounded_rect_path(cr, btn_rect.x, btn_rect.y, btn_rect.w, btn_rect.h, btn_h / 2.0)
        cr.set_source_rgba(0.95, 0.36, 0.40, 0.92)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.new_path()
        cr.move_to(
            btn_rect.x + (btn_rect.w - b_ext.width) / 2.0 - b_ext.x_bearing,
            btn_rect.y + (btn_rect.h - b_ext.height) / 2.0 - b_ext.y_bearing,
        )
        cr.show_text(btn_lbl)
        cr.restore()
        return ActionPillLayout(Rect(px, py, pw, ph), btn_rect)

    def _draw_tour_bubble(self, cr: cairo.Context, pet: PetState) -> ActionPillLayout:
        geo = pet.geometry
        scale = geo.scale
        step = max(0, min(len(TOUR_MESSAGES) - 1, pet.onboarding_step or 0))
        msg = TOUR_MESSAGES[step]
        btn_lbl = "Got it!" if step == len(TOUR_MESSAGES) - 1 else "Next \u2192"
        font_sz = max(9.5, 5.4 * scale)

        cr.save()
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_sz)
        m_ext = cr.text_extents(msg)
        b_ext = cr.text_extents(btn_lbl)

        btn_w = b_ext.width + 14.0
        btn_h = max(17.0, 9.2 * scale)
        pw = max(m_ext.width, btn_w) + 18.0
        ph = m_ext.height + btn_h + 18.0
        px = max(4.0, min(geo.win_w - pw - 4.0, geo.origin_x - pw / 2.0))
        py, _ = self._place_overlay_y(pet, ph, offset_above=37.0, offset_below=52.0)

        _rounded_rect_path(cr, px + 1.2, py + 2.0, pw, ph, 10.0)
        cr.set_source_rgba(0, 0, 0, 0.22)
        cr.fill()
        _rounded_rect_path(cr, px, py, pw, ph, 10.0)
        cr.set_source_rgba(0.28, 0.34, 0.72, 0.96)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.70)
        cr.set_line_width(1.1)
        cr.stroke()

        cr.set_source_rgb(1, 1, 1)
        cr.new_path()
        cr.move_to(px + (pw - m_ext.width) / 2.0 - m_ext.x_bearing, py + 7.0 - m_ext.y_bearing)
        cr.show_text(msg)

        btn_rect = Rect(px + (pw - btn_w) / 2.0, py + ph - btn_h - 6.0, btn_w, btn_h)
        _rounded_rect_path(cr, btn_rect.x, btn_rect.y, btn_rect.w, btn_rect.h, btn_h / 2.0)
        cr.set_source_rgba(1, 1, 1, 0.24)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.new_path()
        cr.move_to(
            btn_rect.x + (btn_rect.w - b_ext.width) / 2.0 - b_ext.x_bearing,
            btn_rect.y + (btn_rect.h - b_ext.height) / 2.0 - b_ext.y_bearing,
        )
        cr.show_text(btn_lbl)
        cr.restore()
        return ActionPillLayout(Rect(px, py, pw, ph), btn_rect)
