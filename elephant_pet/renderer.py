"""Upgraded sculpted-2D Cairo vector renderer for the Desktop Baby Elephant."""

from __future__ import annotations

import math
from dataclasses import dataclass

import cairo

from .constants import (
    BLUSH,
    EAR_DARK,
    EAR_IDLE_FLAP,
    EAR_LIGHT,
    EAR_WALK_FLAP,
    EYE_DARK,
    FOOD_BOUNCE_AMOUNT,
    FOOD_VISIBLE_TICKS,
    GESTURE_ICONS,
    HAPPY_BOUNCE_AMOUNT,
    HEART_TICKS,
    INNER_EAR_BASE,
    INNER_EAR_DARK,
    INNER_EAR_LIGHT,
    MOOD_HAPPY,
    MOOD_SLEEPY,
    MOUTH_COLOR,
    SIT_BODY_DROP,
    SIT_HEAD_DROP,
    SKIN,
    SKIN_DARK,
    SKIN_DEEP,
    SKIN_LIGHT,
    SLEEP_BREATH_AMOUNT,
    SLEEP_BREATH_SPEED,
    SPARKLE_TICKS,
    STATE_SIT,
    STATE_SLEEP,
    STATE_STAND,
    STATE_WALK,
    SURPRISE_BOUNCE_AMOUNT,
    TAIL_WALK_SWING,
    TOENAIL,
    TRUNK_IDLE_SWING,
    TRUNK_WALK_SWING,
    TUSK,
    WALK_BODY_BOB,
)
from .geometry import Rect
from .state import PetState


@dataclass
class ReminderBubbleLayout:
    """Exact window-space hitboxes of the inline water reminder bubble."""

    bubble_rect: Rect
    yes_rect: Rect
    snooze_rect: Rect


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
) -> None:
    _shaded_fill(cr, cx, cy, rx, ry, light, base, dark, light_offset)
    cr.save()
    cr.translate(cx, cy)
    cr.scale(rx, ry)
    cr.new_path()
    cr.arc(0, 0, 1, 0, 2 * math.pi)
    cr.restore()
    cr.fill()


def _draw_tapered_trunk(
    cr: cairo.Context,
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    segments: int = 20,
    base_r: float = 7.2,
    tip_r: float = 3.0,
) -> None:
    """Draw a smooth shaded tapered Bezier trunk with subtle crease marks."""
    pts: list[tuple[float, float, float]] = []
    for i in range(segments + 1):
        t = i / segments
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        r = base_r + (tip_r - base_r) * t
        _draw_shaded_ellipse(cr, x, y, r, r, SKIN_LIGHT, SKIN, SKIN_DARK)
        pts.append((x, y, r))

    # Subtle skin creases across the middle of the trunk for sculpted realism
    cr.save()
    cr.set_source_rgba(SKIN_DEEP[0], SKIN_DEEP[1], SKIN_DEEP[2], 0.24)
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

    # Soft darker tip rim
    tx, ty, tr = pts[-1]
    cr.save()
    cr.set_source_rgba(SKIN_DEEP[0], SKIN_DEEP[1], SKIN_DEEP[2], 0.35)
    cr.new_path()
    cr.arc(tx + 0.5, ty + 0.2, max(1.0, tr * 0.48), 0, 2 * math.pi)
    cr.fill()
    cr.restore()


class ElephantRenderer:
    """Renders PetState onto a Cairo context with crisp shading and UI bubbles."""

    def __init__(self) -> None:
        self.last_reminder_layout: ReminderBubbleLayout | None = None

    def compute_reminder_layout(self, pet: PetState, cr: cairo.Context) -> ReminderBubbleLayout:
        """Compute window-space rectangles for the inline water reminder bubble."""
        geo = pet.geometry
        scale = geo.scale
        font_size = max(10.0, 6.2 * scale)
        btn_font_size = max(9.0, 5.4 * scale)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_size)
        text = pet.reminders.text
        ext = cr.text_extents(text)
        drop_space = font_size * 1.15

        cr.set_font_size(btn_font_size)
        yes_label = "Drank \u2713"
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

        bw = max(ext.width + drop_space, row_w) + pad_x * 2
        bh = ext.height + 5.0 * (scale / 2.0) + btn_h + pad_y * 2

        bx = max(4.0, min(geo.win_w - bw - 4.0, geo.origin_x - bw / 2.0))
        by = 4.0

        btn_y = by + bh - pad_y - btn_h
        row_x = bx + (bw - row_w) / 2.0
        yes_rect = Rect(row_x, btn_y, yes_w, btn_h)
        snooze_rect = Rect(row_x + yes_w + btn_gap, btn_y, snooze_w, btn_h)
        bubble_rect = Rect(bx, by, bw, bh)
        return ReminderBubbleLayout(bubble_rect, yes_rect, snooze_rect)

    def draw(self, cr: cairo.Context, pet: PetState) -> None:
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        geo = pet.geometry
        scale = geo.scale
        base_x = geo.origin_x
        base_y = geo.origin_y
        bob = self._compute_bob(pet) * scale

        # Ground contact shadow shrinks and softens as the elephant jumps upward
        jump_lift = max(0.0, -bob / max(scale, 0.1))
        shadow_scale = max(0.65, 1.0 - jump_lift * 0.04)
        shadow_alpha = max(0.11, 0.24 - jump_lift * 0.015)
        if pet.state in (STATE_SIT, STATE_SLEEP):
            shadow_scale *= 1.08
            shadow_alpha = min(0.28, shadow_alpha + 0.04)

        cr.save()
        cr.translate(base_x, base_y + 47.0 * scale)
        cr.scale(1.0, 0.24)
        grad = cairo.RadialGradient(0, 0, 2, 0, 0, 36.0 * scale * shadow_scale)
        grad.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, shadow_alpha)
        grad.add_color_stop_rgba(0.7, 0.0, 0.0, 0.0, shadow_alpha * 0.55)
        grad.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(0, 0, 36.0 * scale * shadow_scale, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        # Elephant local space (anchored near feet for natural squash & stretch)
        feet_anchor_y = 46.0 * scale
        cr.save()
        cr.translate(base_x, base_y + bob + feet_anchor_y)
        cr.scale(pet.scale_x, pet.scale_y)
        cr.translate(0.0, -feet_anchor_y)
        if pet.direction < 0:
            cr.scale(-1.0, 1.0)
        cr.scale(scale, scale)

        sit = pet.state == STATE_SIT
        sleeping = pet.state == STATE_SLEEP
        breathe = self._compute_breathe(pet)

        if sleeping:
            head_y = -6.0
            self._draw_tail(cr, pet, sit=False, sleeping=True)
            self._draw_tucked_sleep_feet(cr)
            self._draw_body(cr, pet, sit=False, sleeping=True, breathe_amt=breathe)
            self._draw_ears(cr, head_y, EAR_IDLE_FLAP * 0.45, pet)
            self._draw_head(cr, head_y, sleeping=True, shake_x=0.0)
            self._draw_trunk(cr, pet, head_y, sit=False, sleeping=True)
            self._draw_face(cr, pet, head_y, shake_x=0.0, sleeping=True)
            self._draw_sleep_zs(cr, pet)
        else:
            head_y = -10.0 + (SIT_HEAD_DROP if sit else 0.0)
            head_shake = 0.0
            if pet.reaction == "head_tickled":
                head_shake = 1.2 * math.sin(pet.frame * 0.42)
            elif pet.reaction == "surprise":
                head_shake = 0.45 * math.sin(pet.frame * 0.55)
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
            self._draw_tail(cr, pet, sit=sit, sleeping=False)
            self._draw_legs(cr, pet, sit=sit)
            self._draw_body(cr, pet, sit=sit, sleeping=False, breathe_amt=breathe)
            self._draw_ears(cr, head_y, flap_amt, pet)
            self._draw_head(cr, head_y, sleeping=False, shake_x=head_shake)
            self._draw_trunk(cr, pet, head_y, sit=sit, sleeping=False)
            self._draw_face(cr, pet, head_y, shake_x=head_shake, sleeping=False)
            self._draw_food_if_eating(cr, pet)
            self._draw_droplets(cr, pet)
            self._draw_notes(cr, pet)

        self._draw_hearts(cr, pet)
        self._draw_sparkles(cr, pet)
        cr.restore()

        # Overlay UI elements in crisp window space (never mirrored or squashed)
        if pet.reminders.prompt_active:
            self.last_reminder_layout = self.compute_reminder_layout(pet, cr)
            self._draw_reminder_bubble(cr, pet, self.last_reminder_layout)
        else:
            self.last_reminder_layout = None
            if pet.reaction_text:
                self._draw_speech_bubble(cr, pet, pet.reaction_text)

        if pet.action in GESTURE_ICONS and not pet.reminders.prompt_active:
            self._draw_icon_badge(cr, pet, GESTURE_ICONS[pet.action])

    # ------------------------------------------------------------------
    # Motion helpers
    # ------------------------------------------------------------------
    def _compute_bob(self, pet: PetState) -> float:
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
        if pet.reaction == "trunk_tickled":
            return -0.5 * abs(math.sin(pet.frame * 0.35))
        if pet.reaction == "head_tickled":
            return -0.6 * abs(math.sin(pet.frame * 0.35))
        return 0.0

    def _compute_breathe(self, pet: PetState) -> float:
        if (
            pet.state in (STATE_STAND, STATE_SIT, STATE_SLEEP)
            and pet.reaction is None
            and pet.action is None
        ):
            return 0.8 * math.sin(pet.frame * 0.04)
        return 0.0

    def _compute_ear_flap(self, pet: PetState) -> float:
        if pet.state == STATE_WALK:
            flap = EAR_WALK_FLAP * math.sin(pet.leg_phase)
        else:
            flap = EAR_IDLE_FLAP * math.sin(pet.frame * 0.08)

        if pet.action == "flap":
            flap = 16.0 * math.sin(pet.frame * 0.5)
        elif pet.reaction == "happy":
            flap = 9.0 * math.sin(pet.frame * 0.45)
        elif pet.reaction == "surprise":
            flap = 14.0 * math.sin(pet.frame * 0.65)
        elif pet.reaction == "ear_tickled":
            flap = 13.0 * math.sin(pet.frame * 0.58)
        elif (
            pet.state == STATE_STAND
            and pet.idle_reaction_type == "ear"
            and pet.idle_reaction_ticks > 0
        ):
            flap = EAR_IDLE_FLAP * 1.35 * math.sin(pet.frame * 0.25)
        return flap

    # ------------------------------------------------------------------
    # Anatomy
    # ------------------------------------------------------------------
    def _draw_tail(self, cr: cairo.Context, pet: PetState, sit: bool, sleeping: bool) -> None:
        if pet.reaction == "tail_tickled":
            sway = 5.5 * math.sin(pet.frame * 0.34)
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
        cr.set_source_rgb(*SKIN_DARK)
        cr.set_line_width(2.4)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path()
        cr.move_to(-32, 13)
        cr.curve_to(-41, 18, -41, 29 + sway, -35, 34 + sway)
        cr.stroke()

        # Cute dark tuft at tail tip
        _draw_shaded_ellipse(cr, -34.5, 35.5 + sway, 2.7, 3.2, SKIN_DARK, SKIN_DEEP, (0.14, 0.15, 0.18))
        cr.set_source_rgba(SKIN_DEEP[0], SKIN_DEEP[1], SKIN_DEEP[2], 0.85)
        cr.set_line_width(1.1)
        for ox in (-1.4, 0.0, 1.4):
            cr.new_path()
            cr.move_to(-34.5 + ox * 0.6, 36.5 + sway)
            cr.line_to(-34.5 + ox * 1.3, 39.2 + sway)
            cr.stroke()
        cr.restore()

    def _draw_tucked_sleep_feet(self, cr: cairo.Context) -> None:
        for fx, fy in ((-19.0, 42.5), (15.0, 43.0)):
            _draw_shaded_ellipse(cr, fx, fy, 7.0, 3.6, SKIN, SKIN_DARK, SKIN_DEEP)
            self._draw_toenails(cr, fx + 2.2, fy + 2.1, count=2)

    def _draw_toenails(self, cr: cairo.Context, cx: float, cy: float, count: int = 3) -> None:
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

    def _draw_legs(self, cr: cairo.Context, pet: PetState, sit: bool) -> None:
        foot_tap = 2.2 * math.sin(pet.frame * 0.28) if pet.reaction == "foot_tapped" else 0.0

        if sit:
            for x, y in ((-15, 40), (-2, 41), (12, 40)):
                tap = foot_tap * 0.75 if (pet.reaction == "foot_tapped" and x == 12) else 0.0
                _draw_shaded_ellipse(cr, x + tap, y, 4.6, 6.0, SKIN_LIGHT, SKIN, SKIN_DARK)
                _draw_shaded_ellipse(cr, x + 1 + tap, y + 6, 5.6, 2.6, (0.69, 0.71, 0.75), SKIN_DARK, SKIN_DEEP)
                self._draw_toenails(cr, x + 1 + tap, y + 6.5, count=2)
            return

        if pet.state == STATE_WALK:
            phase = pet.leg_phase
        elif pet.state == STATE_STAND:
            phase = pet.walk_stop_phase
        else:
            phase = 0.0

        left = math.sin(phase)
        right = math.sin(phase + math.pi)

        for x, y, movement in ((-20, 37, left), (-8, 38, right), (10, 38, right), (22, 37, left)):
            swing = movement * 1.35 + (foot_tap if pet.reaction == "foot_tapped" and x == 22 else 0.0)
            lift = max(0.0, movement) * 0.7 if pet.state == STATE_WALK else 0.0
            lx = x + swing
            ly = y - lift
            _draw_shaded_ellipse(cr, lx, ly, 4.6, 8.2, SKIN_LIGHT, SKIN, SKIN_DARK)
            _draw_shaded_ellipse(cr, lx, ly + 8, 5.6, 2.6, (0.69, 0.71, 0.75), SKIN_DARK, SKIN_DEEP)
            self._draw_toenails(cr, lx, ly + 8.4, count=2)

    def _draw_body(
        self,
        cr: cairo.Context,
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

        _draw_shaded_ellipse(cr, cx, cy, rx, ry, SKIN_LIGHT, SKIN, SKIN_DARK)

        # Soft radial belly highlight (blends seamlessly instead of hard circle)
        cr.save()
        grad = cairo.RadialGradient(cx + 2, cy + 4, 0, cx + 2, cy + 4, 15.0)
        grad.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.22)
        grad.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(cx + 2, cy + 4, 15.0, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

    def _draw_ears(self, cr: cairo.Context, head_y: float, flap_amt: float, pet: PetState) -> None:
        # Rear ear
        cr.save()
        cr.translate(5, head_y - 1)
        _shaded_fill(cr, 3, 5, 16, 21, EAR_LIGHT, EAR_DARK, SKIN_DEEP, light_offset=(-0.3, -0.3))
        cr.new_path()
        cr.move_to(3, -13)
        cr.curve_to(-9, -14, -14, -5, -12, 6)
        cr.curve_to(-10, 17, -3, 23, 5, 19)
        cr.curve_to(12, 15, 14, 5, 11, -4)
        cr.curve_to(10, -10, 7, -13, 3, -13)
        cr.close_path()
        cr.fill()
        cr.restore()

        # Main front ear
        cr.save()
        cr.translate(2, head_y - 1)
        ear_flap = flap_amt
        if pet.state == STATE_STAND and pet.idle_reaction_type == "ear" and pet.idle_reaction_ticks > 0:
            ear_flap *= math.sin(pet.frame * 0.35)
        cr.rotate(math.radians(ear_flap * 0.35))

        _shaded_fill(cr, -1, 4, 22, 25, EAR_LIGHT, EAR_DARK, SKIN_DEEP, light_offset=(-0.3, -0.3))
        cr.new_path()
        cr.move_to(-1, -20)
        cr.curve_to(-18, -21, -25, -8, -23, 6)
        cr.curve_to(-21, 20, -10, 27, 2, 22)
        cr.curve_to(12, 17, 16, 4, 12, -8)
        cr.curve_to(9, -17, 5, -21, -1, -20)
        cr.close_path()
        cr.fill()

        # Warm soft pink-gray inner ear gradient
        _shaded_fill(cr, -4, 2, 14, 17, INNER_EAR_LIGHT, INNER_EAR_BASE, INNER_EAR_DARK, light_offset=(-0.2, -0.2))
        cr.new_path()
        cr.move_to(-2, -14)
        cr.curve_to(-13, -14, -18, -5, -16, 5)
        cr.curve_to(-14, 15, -7, 20, 0, 16)
        cr.curve_to(7, 12, 9, 3, 7, -6)
        cr.curve_to(6, -11, 3, -14, -2, -14)
        cr.close_path()
        cr.fill()
        cr.restore()

    def _draw_head(
        self,
        cr: cairo.Context,
        head_y: float,
        sleeping: bool,
        shake_x: float,
    ) -> None:
        head_x = 18 + shake_x
        rx = 16.5 if sleeping else 18.2
        ry = 15.5 if sleeping else 17.2
        _draw_shaded_ellipse(cr, head_x, head_y, rx, ry, SKIN_LIGHT, SKIN, SKIN_DARK)

        # Tiny baby-elephant crown tuft
        cr.save()
        cr.set_source_rgb(*SKIN_DARK)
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
        pet: PetState,
        head_y: float,
        sit: bool,
        sleeping: bool,
    ) -> None:
        if not sleeping and pet.action in ("wave", "spray", "trumpet", "eat"):
            raise_amt = 28.0 + 3.0 * math.sin(pet.frame * 0.25)
            if pet.reaction == "happy":
                raise_amt += 2.5 * math.sin(pet.frame * 0.55)
            elif pet.reaction == "surprise":
                raise_amt += 5.0 * math.sin(pet.frame * 0.8)

            if pet.action == "eat":
                p0 = (29.0, head_y + 7.0)
                p1 = (38.0, head_y + 4.0 + 3.0 * math.sin(pet.frame * 0.2))
                p2 = (39.0, head_y + 16.0 - 4.0 * math.sin(pet.frame * 0.2))
                tip_r = 3.2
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
            elif pet.state == STATE_STAND and pet.idle_reaction_type == "trunk" and pet.idle_reaction_ticks > 0:
                sway += 1.8 * math.sin(pet.frame * 0.20)

            p0 = (29.0, head_y + 6.0)
            p1 = (35.0 + sway, head_y + (16.0 if sleeping else 18.0))
            p2 = (41.0 + sway, head_y + (26.0 if sleeping else 30.0))
            tip_r = 3.0

        _draw_tapered_trunk(cr, p0, p1, p2, segments=20, base_r=7.0, tip_r=tip_r)

    def _draw_face(
        self,
        cr: cairo.Context,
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

        # Eye expressions
        cr.save()
        if sleeping:
            cr.set_source_rgb(*EYE_DARK)
            cr.set_line_width(1.45)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_path()
            cr.move_to(ex - 3.0, ey)
            cr.curve_to(ex - 1.8, ey + 1.6, ex + 1.8, ey + 1.6, ex + 3.0, ey)
            cr.stroke()
        elif pet.reaction in ("happy", "head_tickled") or pet.action == "eat":
            # Joyful curved upward eye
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
                eye_r = 4.6
                hl_r = 1.35
            elif pet.mood == MOOD_HAPPY:
                eye_r = 3.2
                hl_r = 1.1
            else:
                eye_r = 2.85
                hl_r = 0.95

            cr.set_source_rgb(*EYE_DARK)
            cr.new_path()
            cr.arc(ex, ey, eye_r, 0, 2 * math.pi)
            cr.fill()

            # Primary + secondary eye catchlights
            cr.set_source_rgba(1, 1, 1, 0.96)
            cr.new_path()
            cr.arc(ex - hl_r, ey - hl_r, hl_r, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.65)
            cr.new_path()
            cr.arc(ex + hl_r * 0.9, ey + hl_r * 0.7, hl_r * 0.42, 0, 2 * math.pi)
            cr.fill()

            # Sleepy droopy upper eyelid
            if pet.mood == MOOD_SLEEPY and pet.reaction is None:
                cr.set_source_rgb(*SKIN)
                cr.new_path()
                cr.arc(ex, ey - 0.6, eye_r + 0.4, math.pi, 2 * math.pi)
                cr.close_path()
                cr.fill()
        cr.restore()

        # Soft cheek blush
        blush_alpha = 0.68 if pet.reaction == "happy" else (0.55 if pet.reaction == "surprise" else 0.42)
        blush_r = 4.0 if pet.reaction == "happy" else 3.3
        cr.save()
        grad = cairo.RadialGradient(head_x + 8, head_y + 6.5, 0, head_x + 8, head_y + 6.5, blush_r)
        grad.add_color_stop_rgba(0.0, BLUSH[0], BLUSH[1], BLUSH[2], blush_alpha)
        grad.add_color_stop_rgba(1.0, BLUSH[0], BLUSH[1], BLUSH[2], 0.0)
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

        # Mouth / expression (every branch cleanly fills or strokes)
        cr.save()
        cr.set_source_rgb(*MOUTH_COLOR)
        cr.set_line_width(1.35)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path()
        if sleeping:
            cr.move_to(head_x + 6.5, head_y + 12.2)
            cr.curve_to(head_x + 8, head_y + 13.4, head_x + 10, head_y + 13.4, head_x + 11.2, head_y + 12.2)
            cr.stroke()
        elif pet.action == "trumpet":
            cr.arc(head_x + 8, head_y + 12, 3.2, 0, math.pi)
            cr.stroke()
        elif pet.action == "eat":
            cr.arc(head_x + 8, head_y + 12, 3.4, 0, math.pi)
            cr.stroke()
        elif pet.reaction == "happy":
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

    # ------------------------------------------------------------------
    # Foods & particles
    # ------------------------------------------------------------------
    def _draw_food_if_eating(self, cr: cairo.Context, pet: PetState) -> None:
        if pet.action != "eat" or not pet.food_type:
            return
        progress = (FOOD_VISIBLE_TICKS - pet.food_ticks_left) / max(1, FOOD_VISIBLE_TICKS)
        fx = 48.0 - progress * 22.0
        fy = 12.0 - progress * 5.0 - FOOD_BOUNCE_AMOUNT * math.sin(progress * math.pi)
        self._draw_food(cr, pet.food_type, fx, fy)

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
        if pet.direction < 0:
            cr.scale(-1.0, 1.0)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.0)
        for n in pet.notes:
            alpha = max(0.0, min(1.0, n["life"] / 36.0))
            nx = -n["x"] if pet.direction < 0 else n["x"]
            cr.set_source_rgba(0.25, 0.55, 0.95, alpha * 0.95)
            cr.new_path()
            cr.move_to(nx, n["y"])
            cr.show_text(n["glyph"])
        cr.restore()

    def _draw_sleep_zs(self, cr: cairo.Context, pet: PetState) -> None:
        cr.save()
        if pet.direction < 0:
            cr.scale(-1.0, 1.0)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        for idx in range(3):
            phase = (pet.frame + idx * 28) % 84
            t = phase / 84.0
            alpha = (1.0 - t) * 0.90
            size = 6.5 + t * 5.0
            zx = (20.0 + idx * 4.0 + math.sin(t * 4.0 + idx) * 2.2)
            if pet.direction < 0:
                zx = -zx
            zy = -30.0 - t * 22.0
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

    # ------------------------------------------------------------------
    # Window-space bubbles & badges
    # ------------------------------------------------------------------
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
        by = max(4.0, geo.origin_y - 46.0 * scale - bh)
        r = min(8.0, bh / 2.2)

        # Soft shadow
        _rounded_rect_path(cr, bx + 1.2, by + 2.0, bw, bh, r)
        cr.set_source_rgba(0, 0, 0, 0.18)
        cr.fill()

        # Crisp white bubble with subtle border
        _rounded_rect_path(cr, bx, by, bw, bh, r)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        cr.fill_preserve()
        cr.set_source_rgba(0.25, 0.30, 0.38, 0.18)
        cr.set_line_width(1.0)
        cr.stroke()

        # Pointer clamped under the bubble
        ptr_x = max(bx + r + 4.0, min(bx + bw - r - 4.0, geo.origin_x))
        cr.new_path()
        cr.move_to(ptr_x - 4.5, by + bh - 0.5)
        cr.line_to(ptr_x, by + bh + 5.5)
        cr.line_to(ptr_x + 4.5, by + bh - 0.5)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        cr.fill()

        # Text
        cr.set_source_rgb(0.12, 0.14, 0.18)
        tx = bx + (bw - ext.width) / 2.0 - ext.x_bearing
        ty = by + (bh - ext.height) / 2.0 - ext.y_bearing
        cr.new_path()
        cr.move_to(tx, ty)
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

        cr.save()
        # Shadow
        _rounded_rect_path(cr, b.x + 1.5, b.y + 2.5, b.w, b.h, r)
        cr.set_source_rgba(0, 0, 0, 0.22)
        cr.fill()

        # Ocean-blue gradient bubble
        grad = cairo.LinearGradient(b.x, b.y, b.x, b.y + b.h)
        grad.add_color_stop_rgba(0.0, 0.13, 0.58, 0.90, 0.96)
        grad.add_color_stop_rgba(1.0, 0.08, 0.44, 0.76, 0.96)
        _rounded_rect_path(cr, b.x, b.y, b.w, b.h, r)
        cr.set_source(grad)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.75)
        cr.set_line_width(1.1)
        cr.stroke()

        # Pointer triangle
        ptr_x = max(b.x + r + 4.0, min(b.x + b.w - r - 4.0, geo.origin_x))
        cr.new_path()
        cr.move_to(ptr_x - 5.5, b.y + b.h - 0.5)
        cr.line_to(ptr_x, b.y + b.h + 6.0)
        cr.line_to(ptr_x + 5.5, b.y + b.h - 0.5)
        cr.close_path()
        cr.set_source_rgba(0.08, 0.44, 0.76, 0.96)
        cr.fill()

        # Prompt text with crisp vector water droplet icon (avoids Cairo emoji box)
        font_sz = max(10.0, 6.2 * scale)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(font_sz)
        text = pet.reminders.text
        ext = cr.text_extents(text)
        drop_space = font_sz * 1.15
        group_w = drop_space + ext.width
        start_x = b.x + (b.w - group_w) / 2.0
        ty = b.y + 6.0 * (scale / 2.0) - ext.y_bearing

        dx = start_x + font_sz * 0.36
        dy = ty - ext.height * 0.45
        dr = font_sz * 0.36
        cr.new_path()
        cr.move_to(dx, dy - dr * 1.35)
        cr.curve_to(dx + dr * 1.15, dy - dr * 0.15, dx + dr * 1.05, dy + dr * 1.05, dx, dy + dr * 1.05)
        cr.curve_to(dx - dr * 1.05, dy + dr * 1.05, dx - dr * 1.15, dy - dr * 0.15, dx, dy - dr * 1.35)
        cr.close_path()
        cr.set_source_rgba(0.68, 0.90, 1.0, 0.98)
        cr.fill()

        cr.set_source_rgb(1, 1, 1)
        cr.new_path()
        cr.move_to(start_x + drop_space - ext.x_bearing, ty)
        cr.show_text(text)

        # Inline buttons
        btn_font = max(9.0, 5.4 * scale)
        cr.set_font_size(btn_font)
        for rect, label, fill, fg in (
            (y_btn, "Drank \u2713", (0.19, 0.76, 0.44, 0.98), (1.0, 1.0, 1.0)),
            (s_btn, "Later", (1.0, 1.0, 1.0, 0.24), (1.0, 1.0, 1.0)),
        ):
            _rounded_rect_path(cr, rect.x, rect.y, rect.w, rect.h, rect.h / 2.0)
            cr.set_source_rgba(*fill)
            cr.fill()
            b_ext = cr.text_extents(label)
            cr.set_source_rgb(*fg)
            cr.new_path()
            cr.move_to(
                rect.x + (rect.w - b_ext.width) / 2.0 - b_ext.x_bearing,
                rect.y + (rect.h - b_ext.height) / 2.0 - b_ext.y_bearing,
            )
            cr.show_text(label)
        cr.restore()

    def _draw_icon_badge(self, cr: cairo.Context, pet: PetState, icon: str) -> None:
        geo = pet.geometry
        scale = geo.scale
        radius = max(9.0, 6.4 * scale)
        cx = min(geo.win_w - radius - 4.0, geo.origin_x + 38.0 * scale)
        cy = max(radius + 4.0, geo.origin_y - 24.0 * scale)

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

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(radius * 1.05)
        ext = cr.text_extents(icon)
        cr.set_source_rgb(0.1, 0.1, 0.1)
        cr.new_path()
        cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy - ext.height / 2.0 - ext.y_bearing)
        cr.show_text(icon)
        cr.restore()
