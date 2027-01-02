"""Pure headless state machine for the Desktop Baby Elephant (no GTK dependency)."""

from __future__ import annotations

import datetime
import math
import random
from typing import Callable, Optional

from .audio import SoundManager
from .config import PetConfig
from .constants import (
    BLINK_DURATION_TICKS,
    BLINK_MAX_TICKS,
    BLINK_MIN_TICKS,
    BODY_REACTION_TICKS,
    BUBBLES_TICKS,
    CONFETTI_COLORS,
    CONFETTI_TICKS,
    DANCE_TICKS,
    EAR_REACTION_TICKS,
    EYE_BREAK_SECONDS,
    EYE_BREAK_TICKS,
    FEED_TICKS,
    FOOD_MESSAGES,
    FOOD_TYPES,
    FOOD_VISIBLE_TICKS,
    FOOD_XP,
    FOOT_REACTION_TICKS,
    GESTURE_TICKS,
    HEAD_REACTION_TICKS,
    HEART_TICKS,
    IDLE_INTERVAL_MAX_TICKS,
    IDLE_INTERVAL_MIN_TICKS,
    IDLE_REACTION_MAX_TICKS,
    IDLE_REACTION_MIN_TICKS,
    INTERACTION_BODY,
    INTERACTION_COOLDOWN_TICKS,
    INTERACTION_EAR,
    INTERACTION_FOOT,
    INTERACTION_HEAD,
    INTERACTION_MEMORY_TICKS,
    INTERACTION_NONE,
    INTERACTION_TAIL,
    INTERACTION_TRUNK,
    MOOD_EXCITED,
    MOOD_HAPPY,
    MOOD_NEUTRAL,
    MOOD_SLEEPY,
    NAMASKARAM_TICKS,
    OUTFIT_AUTO,
    REACTION_TICKS,
    SLEEPY_BLINK_MAX_TICKS,
    SLEEPY_BLINK_MIN_TICKS,
    SPARKLE_TICKS,
    SPIN_TICKS,
    STATE_SIT,
    STATE_SLEEP,
    STATE_STAND,
    STATE_WALK,
    STREAK_MILESTONES,
    SURPRISE_TICKS,
    TAIL_REACTION_TICKS,
    TIME_CHECK_INTERVAL_TICKS,
    TIME_DAY,
    TIME_EVENING,
    TIME_MORNING,
    TIME_NIGHT,
    TOY_TICKS,
    TOY_TYPES,
    TRUNK_REACTION_TICKS,
    VALID_MOODS,
    WALK_LEG_SWING,
    WALK_SOUND_INTERVAL_FRAMES,
    XP_BREAK,
    XP_FEED,
    XP_FETCH,
    XP_FOCUS,
    XP_PLAY,
    XP_WATER,
    YAWN_TICKS,
)
from .focus import FocusTimer
from .geometry import PetGeometry
from .reminders import WaterReminderController


def compute_time_period(hour: int) -> str:
    if 5 <= hour < 10:
        return TIME_MORNING
    if 10 <= hour < 17:
        return TIME_DAY
    if 17 <= hour < 21:
        return TIME_EVENING
    return TIME_NIGHT


class PetState:
    """Encapsulates all pet animation, focus, toy, patrol, and particle state."""

    def __init__(
        self,
        config: PetConfig,
        geometry: PetGeometry,
        screen_w: int,
        screen_h: int,
        screen_x: int = 0,
        screen_y: int = 0,
        sound: Optional[SoundManager] = None,
        reminders: Optional[WaterReminderController] = None,
        focus: Optional[FocusTimer] = None,
        rng: Optional[random.Random] = None,
        hour_fn: Optional[Callable[[], int]] = None,
        date_fn: Optional[Callable[[], datetime.date]] = None,
    ) -> None:
        self.config = config
        self.geometry = geometry
        self.screen_x = screen_x
        self.screen_y = screen_y
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.sound = sound or SoundManager(enabled=False)
        self.reminders = reminders or WaterReminderController(config)
        self.focus = focus or FocusTimer()
        self._rng = rng or random.Random()
        self._hour_fn = hour_fn or (lambda: datetime.datetime.now().hour)
        self._date_fn = date_fn or datetime.date.today

        # Position & patrol (respects dock bottom_margin & edge_margin)
        self.walk_waypoints = self.geometry.compute_waypoints(
            screen_w,
            screen_h,
            margin=config.edge_margin,
            bottom_margin=config.bottom_margin,
            screen_x=screen_x,
            screen_y=screen_y,
        )
        self.home = self.walk_waypoints[0]
        if (
            config.remember_position
            and config.last_x is not None
            and config.last_y is not None
        ):
            self.x, self.y = self.geometry.clamp_to_screen(
                float(config.last_x),
                float(config.last_y),
                screen_w,
                screen_h,
                screen_x,
                screen_y,
                bottom_margin=config.bottom_margin,
                edge_margin=config.edge_margin,
            )
            if config.snap_to_edges:
                self.x, self.y = self.geometry.snap_to_screen_edges(
                    self.x,
                    self.y,
                    screen_w,
                    screen_h,
                    screen_x=screen_x,
                    screen_y=screen_y,
                    edge_margin=config.edge_margin,
                    bottom_margin=config.bottom_margin,
                    force_nearest=True,
                )
        else:
            self.x, self.y = self.home

        self.direction = -1
        self.facing_scale = -1.0  # Smooth horizontal turn easing (-1..+1)
        self.facing_angle = 0.0  # Smooth depth turn: 0.0 = front (facing user), 1.0 = side profile
        self.state = STATE_STAND
        self.auto_walking = False
        self.follow_mouse = False
        self.cursor_screen_pos: Optional[tuple[float, float]] = None
        self.fetch_target: Optional[tuple[float, float]] = None
        self.one_shot_target: Optional[tuple[float, float]] = None
        self.walk_index = 0
        self.dragging = False
        self.auto_slept_by_idle = False
        self.music_bobbing = False
        self._last_music_track = ""
        self._low_battery_notified = False
        self._last_battery_charging: Optional[bool] = None
        self.eye_break_ticks_left = 0
        self.eye_break_total_ticks = EYE_BREAK_TICKS

        # Animation clocks & physics
        self.frame = 0
        self.leg_phase = 0.0
        self.walk_stop_phase = 0.0
        self.walk_blend = 0.0  # Smooth 0..1 ramp for photo articulated walk start/stop
        self.patrol_pause_ticks = 0  # Corner pause countdown while patrolling
        self.wake_stretch_ticks = 0  # Cozy stretch animation after waking from sleep
        self._resume_walk_after_reminder = False
        self._saved_auto_walking = False
        self._saved_one_shot_target: Optional[tuple[float, float]] = None
        self._last_footfall_quarter = -1
        self._pending_double_blink = False
        self.last_walk_sound_frame = 0
        self.scale_x = 1.0
        self.scale_y = 1.0

        # Smooth blinking & gradual eyelid close/open (0.0 open .. 1.0 closed)
        self.blink = False
        self.blink_ticks = 0
        self.eyelid_close = 0.0
        self.next_blink_ticks = self._next_blink_interval()

        # Mood & time-of-day
        self.time_period = compute_time_period(self._hour_fn())
        self.time_check_ticks = TIME_CHECK_INTERVAL_TICKS
        self.mood = (
            MOOD_SLEEPY if self.time_period == TIME_NIGHT else (
                MOOD_EXCITED if self.time_period == TIME_MORNING else MOOD_NEUTRAL
            )
        )
        self.mood_ticks = 0

        # Actions, feeding, toy, reactions
        self.action: Optional[str] = None
        self.action_ticks_left = 0
        self.state_before_action: Optional[str] = None
        self.food_type: Optional[str] = None
        self.food_ticks_left = 0
        self.toy: Optional[dict[str, float | str]] = None
        self.toy_bump_ticks = 0

        self.reaction: Optional[str] = None
        self.reaction_ticks_left = 0
        self.reaction_text: Optional[str] = None

        # Idle autonomy & interaction memory
        self.idle_reaction_ticks = 0
        self.idle_reaction_type: Optional[str] = None
        self.last_idle_reaction_type: Optional[str] = None
        self.idle_time_ticks = 0
        self.next_idle_reaction = self._rng.randint(
            IDLE_INTERVAL_MIN_TICKS, IDLE_INTERVAL_MAX_TICKS
        )
        self.last_interaction = INTERACTION_NONE
        self.last_interaction_ticks = 0
        self.interaction_cooldown_ticks = 0

        # Subtle hover gaze & v5.0 UI/UX state
        self.hover_x = 0.0
        self.hover_y = 0.0
        self.pointer_hovering = False
        self.hover_ticks = 0
        self.hover_alpha = 0.0
        self.hovered_part: Optional[str] = None
        self.hovered_quick_btn: Optional[str] = None
        self.ghost_mode = False
        self.window_alpha = 1.0
        self.fade_target = 1.0
        self.bubble_alpha = 0.0
        self.undo_ticks_left = 0
        self.undo_xp_granted = 0
        self.onboarding_step: Optional[int] = None if config.onboarding_done else 0

        # Particles
        self.droplets: list[dict[str, float]] = []
        self.hearts: list[dict[str, float]] = []
        self.sparkles: list[dict[str, float]] = []
        self.dust_puffs: list[dict[str, float]] = []
        self.notes: list[dict[str, float | str]] = []
        self.soap_bubbles: list[dict[str, float]] = []
        self.confetti: list[dict[str, float | tuple[float, float, float]]] = []
        self.petals: list[dict[str, float | tuple[float, float, float]]] = []

    def active_outfit(self) -> str:
        """Resolve which cosmetic accessory to draw (hats removed)."""
        if self.config.outfit != OUTFIT_AUTO:
            if not self.config.is_outfit_unlocked(self.config.outfit):
                return "none"
            return self.config.outfit
        if self.focus.is_focusing:
            return "glasses"
        if self.time_period == TIME_MORNING:
            return "flower"
        return "none"

    def award_xp(self, amount: int) -> bool:
        """Grant friendship XP and celebrate level-ups with confetti and temple petals."""
        new_lv, leveled = self.config.add_xp(amount)
        if leveled:
            self.spawn_confetti(28)
            self.spawn_petals(18)
            self.spawn_sparkles(10)
            self.sound.play("focus_done")
            self.sound.play("gajjelu_step")
            self.start_reaction("happy", f"Level {new_lv}!")
        return leveled

    def update_environment(
        self,
        idle_ms: Optional[int],
        music_playing: bool,
        music_track: str = "",
        battery_percent: Optional[int] = None,
        battery_charging: Optional[bool] = None,
    ) -> None:
        """Apply desktop idle auto-sleep, MPRIS music vibe & track reaction, and battery awareness."""
        self.music_bobbing = bool(
            self.config.music_vibe_enabled
            and music_playing
            and self.state != STATE_SLEEP
            and not self.focus.is_focusing
        )

        # React gently when a new song starts playing
        cleaned_track = music_track.strip()[:28] if isinstance(music_track, str) else ""
        if self.music_bobbing and cleaned_track and cleaned_track != self._last_music_track:
            self._last_music_track = cleaned_track
            if self.action is None and self.reaction is None and not self.reminders.prompt_active:
                self._spawn_note()
                short = cleaned_track if len(cleaned_track) <= 18 else cleaned_track[:17] + "\u2026"
                self.start_reaction("happy", f"Now: {short}")
        elif not music_playing:
            self._last_music_track = ""

        # Battery awareness (edge-triggered so it never spams)
        if self.config.battery_awareness_enabled and battery_percent is not None:
            if battery_charging is True and self._last_battery_charging is False:
                self._low_battery_notified = False
                if self.state != STATE_SLEEP and not self.reminders.prompt_active:
                    self.spawn_sparkles(6)
                    self.start_reaction("happy", f"Charging! ({battery_percent}%)")
            elif (
                battery_charging is False
                and battery_percent <= 20
                and not self._low_battery_notified
                and self.state != STATE_SLEEP
                and self.action is None
                and not self.reminders.prompt_active
            ):
                self._low_battery_notified = True
                self.set_mood(MOOD_SLEEPY, 400)
                self.trigger_action("yawn")
                self.reaction_text = f"Low battery ({battery_percent}%)"
                self.reaction_ticks_left = 75
            elif battery_percent > 25:
                self._low_battery_notified = False
            self._last_battery_charging = battery_charging

        if not self.config.auto_sleep_enabled or idle_ms is None:
            return
        threshold_ms = max(1, int(self.config.auto_sleep_min)) * 60_000
        if (
            idle_ms >= threshold_ms
            and self.state != STATE_SLEEP
            and not self.focus.is_focusing
            and not self.dragging
            and self.action is None
        ):
            self.auto_slept_by_idle = True
            self.sleep()
        elif self.auto_slept_by_idle and self.state == STATE_SLEEP and idle_ms < 5_000:
            self.auto_slept_by_idle = False
            self.wake_up()
            self.trigger_action("namaskaram")
            self.reaction = "happy"
            self.reaction_text = "Welcome back!"
            self.reaction_ticks_left = 65
            if self._date_fn().month == 2 and self._date_fn().day == 14:
                self.spawn_hearts(5)

    def greet_on_start(self) -> None:
        """Gentle Namaskaram greeting when the companion launches."""
        if self.state == STATE_SLEEP or self.onboarding_step is not None:
            return
        period = self.time_period
        if period == TIME_MORNING:
            msg = "Namaskaram! Good morning"
        elif period == TIME_EVENING:
            msg = "Namaskaram! Good evening"
        else:
            msg = "Namaskaram!"
        self.trigger_action("namaskaram")
        self.reaction = "happy"
        self.reaction_text = msg
        self.reaction_ticks_left = 70

    def start_eye_break(self, seconds: int = EYE_BREAK_SECONDS) -> None:
        """Start the visual 20-20-20 eye-break countdown ring."""
        total = max(25, int(seconds) * 25)
        self.eye_break_total_ticks = total
        self.eye_break_ticks_left = total
        if self.state == STATE_SLEEP:
            self.wake_up()
        self.set_mood(MOOD_HAPPY, total)
        self.sound.play("start")

    def set_follow_mouse(self, enabled: bool) -> None:
        was_enabled = self.follow_mouse
        self.follow_mouse = bool(enabled)
        if self.follow_mouse:
            self._save_walk_state(pause_to_stand=False)
            self.auto_walking = False
            self.one_shot_target = None
            self.fetch_target = None
            self.auto_slept_by_idle = False
            if self.state == STATE_SLEEP:
                self.wake_up()
            self.sound.play("start")
        elif was_enabled:
            self._resume_walk_after_reminder_now()

    def set_cursor_target(self, px: float, py: float) -> None:
        self.cursor_screen_pos = (px, py)

    def start_fetch(self, ball_cx: float, ball_cy: float) -> None:
        self._save_walk_state(pause_to_stand=False)
        if self.state == STATE_SLEEP:
            self.wake_up()
        self.auto_walking = False
        self.follow_mouse = False
        self.auto_slept_by_idle = False
        tx = ball_cx - self.geometry.origin_x
        ty = ball_cy - (self.geometry.origin_y + 38.0 * self.geometry.scale)
        self.fetch_target = self.geometry.clamp_to_screen(
            tx, ty, self.screen_w, self.screen_h, self.screen_x, self.screen_y
        )
        self.one_shot_target = None
        self.state = STATE_WALK
        self.sound.play("toy")

    def finish_fetch(self) -> None:
        self.fetch_target = None
        self.walk_stop_phase = self.leg_phase
        self.state = STATE_STAND
        self.set_mood(MOOD_EXCITED, 240)
        self.impulse_squash(0.90, 1.14)
        self.spawn_sparkles(8)
        self.sound.play("toy")
        self.award_xp(XP_FETCH)
        if self.reaction is None:
            self.start_reaction("happy", "Got it!")
        self._resume_walk_after_reminder_now(repick_corner=True)

    def _next_blink_interval(self) -> int:
        if getattr(self, "mood", MOOD_NEUTRAL) == MOOD_SLEEPY:
            return self._rng.randint(SLEEPY_BLINK_MIN_TICKS, SLEEPY_BLINK_MAX_TICKS)
        return self._rng.randint(BLINK_MIN_TICKS, BLINK_MAX_TICKS)

    def _reset_idle_timer(self, extra_min: int = 0, extra_max: int = 0) -> None:
        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.idle_time_ticks = 0
        self.next_idle_reaction = self._rng.randint(
            IDLE_INTERVAL_MIN_TICKS + extra_min,
            IDLE_INTERVAL_MAX_TICKS + extra_max,
        )

    def update_geometry(
        self,
        geometry: PetGeometry,
        screen_w: int,
        screen_h: int,
        screen_x: int = 0,
        screen_y: int = 0,
    ) -> None:
        old_anchor_x = self.x + self.geometry.origin_x
        old_anchor_y = self.y + self.geometry.win_h
        old_right_x, old_bottom_y = self.walk_waypoints[0]
        old_left_x, old_top_y = self.walk_waypoints[2]
        was_on_left = abs(self.x - old_left_x) <= 2.0
        was_on_right = abs(self.x - old_right_x) <= 2.0
        was_on_top = abs(self.y - old_top_y) <= 2.0
        was_on_bottom = abs(self.y - old_bottom_y) <= 2.0
        bounds_changed = (
            screen_x != self.screen_x
            or screen_y != self.screen_y
            or screen_w != self.screen_w
            or screen_h != self.screen_h
        )
        self.geometry = geometry
        self.screen_x = screen_x
        self.screen_y = screen_y
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.walk_waypoints = geometry.compute_waypoints(
            screen_w,
            screen_h,
            margin=self.config.edge_margin,
            bottom_margin=self.config.bottom_margin,
            screen_x=screen_x,
            screen_y=screen_y,
        )
        self.home = self.walk_waypoints[0]
        new_right_x, new_bottom_y = self.walk_waypoints[0]
        new_left_x, new_top_y = self.walk_waypoints[2]

        new_x = old_anchor_x - geometry.origin_x
        new_y = old_anchor_y - geometry.win_h
        if bounds_changed:
            if was_on_right:
                new_x = new_right_x
            elif was_on_left:
                new_x = new_left_x
            if was_on_bottom:
                new_y = new_bottom_y
            elif was_on_top:
                new_y = new_top_y
        self.x, self.y = geometry.clamp_to_screen(
            new_x,
            new_y,
            screen_w,
            screen_h,
            screen_x,
            screen_y,
            bottom_margin=self.config.bottom_margin,
            edge_margin=self.config.edge_margin,
        )
        if self.config.snap_to_edges:
            self.x, self.y = geometry.snap_to_screen_edges(
                self.x,
                self.y,
                screen_w,
                screen_h,
                screen_x=screen_x,
                screen_y=screen_y,
                edge_margin=self.config.edge_margin,
                bottom_margin=self.config.bottom_margin,
                force_nearest=True,
            )
        if self.one_shot_target is not None:
            self.one_shot_target = self.home

    def refresh_margins(self) -> None:
        self.update_geometry(
            self.geometry, self.screen_w, self.screen_h, self.screen_x, self.screen_y
        )

    def set_mood(self, mood: str, ticks: int = 0) -> None:
        if mood in VALID_MOODS:
            self.mood = mood
            self.mood_ticks = max(0, int(ticks))

    def impulse_squash(self, sx: float, sy: float) -> None:
        self.scale_x = sx
        self.scale_y = sy

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------
    def _face_toward(self, dx: float, dy: float) -> None:
        if abs(dx) > 1:
            self.direction = 1 if dx > 0 else -1
        elif abs(dy) > 1:
            mid = self.screen_x + (self.screen_w / 2.0)
            self.direction = 1 if self.x < mid else -1

    def _clear_saved_walk(self) -> None:
        self._resume_walk_after_reminder = False
        self._saved_auto_walking = False
        self._saved_one_shot_target = None

    def _save_walk_state(self, pause_to_stand: bool = True) -> None:
        """Remember active patrol / walk-home state across any interruption."""
        if self._resume_walk_after_reminder:
            if pause_to_stand and self.state == STATE_WALK:
                self.patrol_pause_ticks = 0
                self.walk_stop_phase = self.leg_phase
                self.state = STATE_STAND
            return
        was_walking = (
            self.state == STATE_WALK
            or (self.auto_walking and self.patrol_pause_ticks > 0)
            or self.one_shot_target is not None
        )
        if not was_walking or self.fetch_target is not None or self.follow_mouse:
            return
        self._resume_walk_after_reminder = True
        self._saved_auto_walking = self.auto_walking
        self._saved_one_shot_target = self.one_shot_target
        if pause_to_stand:
            self.patrol_pause_ticks = 0
            self.walk_stop_phase = self.leg_phase
            self.state = STATE_STAND

    def _pick_resume_corner(self) -> None:
        if not self.walk_waypoints:
            return
        nearest = min(
            range(len(self.walk_waypoints)),
            key=lambda i: (self.walk_waypoints[i][0] - self.x) ** 2
            + (self.walk_waypoints[i][1] - self.y) ** 2,
        )
        target = self.walk_waypoints[nearest]
        if abs(target[0] - self.x) <= 5 and abs(target[1] - self.y) <= 5:
            nearest = (nearest + 1) % len(self.walk_waypoints)
        self.walk_index = nearest

    def start_walk(self) -> None:
        self.sound.play("start")
        self._clear_saved_walk()
        self.auto_walking = True
        self.patrol_pause_ticks = 0
        self.follow_mouse = False
        self.fetch_target = None
        self.one_shot_target = None
        self.auto_slept_by_idle = False
        if self.state != STATE_WALK:
            self.leg_phase = 0.0
        self.walk_stop_phase = 0.0
        self.last_walk_sound_frame = self.frame
        self.state = STATE_WALK
        self.walk_waypoints = self.geometry.compute_waypoints(
            self.screen_w,
            self.screen_h,
            margin=self.config.edge_margin,
            bottom_margin=self.config.bottom_margin,
            screen_x=self.screen_x,
            screen_y=self.screen_y,
        )

        if abs(self.x - self.home[0]) <= 5 and abs(self.y - self.home[1]) <= 5:
            self.walk_index = 1
            self.direction = -1
            return

        nearest = min(
            range(len(self.walk_waypoints)),
            key=lambda i: (self.walk_waypoints[i][0] - self.x) ** 2
            + (self.walk_waypoints[i][1] - self.y) ** 2,
        )
        self.walk_index = nearest
        target = self.walk_waypoints[self.walk_index]
        if abs(target[0] - self.x) <= 5 and abs(target[1] - self.y) <= 5:
            self.walk_index = (nearest + 1) % len(self.walk_waypoints)
            target = self.walk_waypoints[self.walk_index]
        self._face_toward(target[0] - self.x, target[1] - self.y)

    def stand(self) -> None:
        self.auto_walking = False
        self.patrol_pause_ticks = 0
        self._clear_saved_walk()
        self.follow_mouse = False
        self.fetch_target = None
        self.one_shot_target = None
        self.auto_slept_by_idle = False
        self._reset_idle_timer()
        self.walk_stop_phase = self.leg_phase if self.state == STATE_WALK else 0.0
        self.state = STATE_STAND
        self.impulse_squash(0.96, 1.04)
        self.set_mood(MOOD_NEUTRAL)

    def sit(self) -> None:
        self.sound.play("stop")
        self.auto_walking = False
        self.patrol_pause_ticks = 0
        self._clear_saved_walk()
        self.follow_mouse = False
        self.fetch_target = None
        self.one_shot_target = None
        self.auto_slept_by_idle = False
        self._reset_idle_timer()
        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.state = STATE_SIT
        self.impulse_squash(1.08, 0.92)

    def sleep(self) -> None:
        self.sound.play("sleep")
        self._save_walk_state(pause_to_stand=False)
        self.auto_walking = False
        self.patrol_pause_ticks = 0
        self.follow_mouse = False
        self.fetch_target = None
        self.one_shot_target = None
        self.last_idle_reaction_type = None
        self._reset_idle_timer()
        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.action = None
        self.action_ticks_left = 0
        self.food_type = None
        self.food_ticks_left = 0
        self.toy = None
        self.reaction = None
        self.reaction_ticks_left = 0
        self.reaction_text = None
        self.state = STATE_SLEEP
        self.impulse_squash(1.08, 0.93)
        self.set_mood(MOOD_SLEEPY)

    def wake_up(self) -> None:
        self.sound.play("wake")
        self.auto_walking = False
        self.patrol_pause_ticks = 0
        self.one_shot_target = None
        self._reset_idle_timer()
        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.wake_stretch_ticks = 32  # Slow cozy wake-up stretch
        self.state = STATE_STAND
        self.impulse_squash(0.92, 1.09)
        self.set_mood(MOOD_NEUTRAL)
        self._resume_walk_after_reminder_now()

    def go_home(self) -> None:
        self.sound.play("home")
        self.auto_walking = False
        self.patrol_pause_ticks = 0
        self._clear_saved_walk()
        self.follow_mouse = False
        self.fetch_target = None
        self.auto_slept_by_idle = False
        self.walk_waypoints = self.geometry.compute_waypoints(
            self.screen_w,
            self.screen_h,
            margin=self.config.edge_margin,
            bottom_margin=self.config.bottom_margin,
            screen_x=self.screen_x,
            screen_y=self.screen_y,
        )
        self.home = self.walk_waypoints[0]
        self.one_shot_target = self.home
        self.leg_phase = 0.0
        self.walk_stop_phase = 0.0
        self.last_walk_sound_frame = self.frame
        self.state = STATE_WALK
        dx = self.one_shot_target[0] - self.x
        self.direction = (1 if dx > 0 else -1) if abs(dx) > 1 else -1

    # ------------------------------------------------------------------
    # Dragging & body-part interactions
    # ------------------------------------------------------------------
    def begin_drag(self) -> None:
        self._save_walk_state(pause_to_stand=False)
        self.dragging = True
        self.auto_walking = False
        self.one_shot_target = None
        if self.state == STATE_WALK:
            self.walk_stop_phase = self.leg_phase
        self.state = STATE_STAND
        self.impulse_squash(0.92, 1.09)
        self._reset_idle_timer()

    def end_drag(self) -> None:
        self.dragging = False
        self.x, self.y = self.geometry.clamp_to_screen(
            self.x,
            self.y,
            self.screen_w,
            self.screen_h,
            self.screen_x,
            self.screen_y,
            bottom_margin=self.config.bottom_margin,
            edge_margin=self.config.edge_margin,
        )
        if self.config.snap_to_edges:
            self.x, self.y = self.geometry.snap_to_screen_edges(
                self.x,
                self.y,
                self.screen_w,
                self.screen_h,
                screen_x=self.screen_x,
                screen_y=self.screen_y,
                edge_margin=self.config.edge_margin,
                bottom_margin=self.config.bottom_margin,
                force_nearest=True,
            )
        self.walk_stop_phase = self.leg_phase
        self.state = STATE_STAND
        self.impulse_squash(1.10, 0.90)
        for _ in range(3):
            self._spawn_dust_puff()
        self.sound.play("gajjelu_step")
        self._reset_idle_timer(extra_min=60, extra_max=120)
        self._resume_walk_after_reminder_now(repick_corner=True)

    def remember_interaction(self, interaction: str) -> None:
        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.last_interaction = interaction
        self.last_interaction_ticks = INTERACTION_MEMORY_TICKS
        self.interaction_cooldown_ticks = INTERACTION_COOLDOWN_TICKS
        self._reset_idle_timer()
        if interaction in (INTERACTION_HEAD, INTERACTION_EAR, INTERACTION_BODY):
            self.set_mood(MOOD_HAPPY, 240)
        elif interaction in (INTERACTION_TRUNK, INTERACTION_FOOT, INTERACTION_TAIL):
            self.set_mood(MOOD_EXCITED, 180)

    def trigger_double_click(self) -> None:
        if self.dragging:
            return
        self.action = None
        self.action_ticks_left = 0
        self.food_type = None
        self.food_ticks_left = 0
        self.set_mood(MOOD_EXCITED, 180)
        self.impulse_squash(0.88, 1.15)
        self.sound.play("gajjelu_step")
        self.start_reaction("surprise", "Whoa!")
        self.spawn_sparkles(6)
        self._resume_walk_after_reminder_now()

    def handle_body_part_click(self, part: str) -> bool:
        if self.reaction is not None:
            return False

        if part == INTERACTION_TAIL:
            self.start_reaction("tail_tickled", "Hey!")
        elif part == INTERACTION_FOOT:
            self.start_reaction("foot_tapped", "Hey!")
        elif part == INTERACTION_TRUNK:
            self.start_reaction("trunk_tickled", "That tickles!")
        elif part == INTERACTION_EAR:
            self.start_reaction("ear_tickled", "Hey!")
        elif part == INTERACTION_HEAD:
            self.start_reaction("head_tickled", None)
            self.spawn_hearts(2)
        elif part == INTERACTION_BODY:
            self.start_reaction("body_tickled", None)
            self.spawn_hearts(1)
        else:
            return False

        self.remember_interaction(part)
        self.impulse_squash(1.06, 0.94)
        return True

    # ------------------------------------------------------------------
    # Actions, feeding, toys, focus, reminders
    # ------------------------------------------------------------------
    def start_feeding(self, food_type: str) -> bool:
        if self.state == STATE_SLEEP or food_type not in FOOD_TYPES:
            return False
        self._save_walk_state(pause_to_stand=True)
        self.food_type = food_type
        self.food_ticks_left = FOOD_VISIBLE_TICKS
        self.toy = None
        self.action = "eat"
        self.action_ticks_left = FEED_TICKS
        self.reaction = None
        self.reaction_ticks_left = 0
        self.reaction_text = None
        self.state_before_action = self.state
        self.auto_walking = False
        self.one_shot_target = None
        self._reset_idle_timer()
        self.sound.play("eat")
        if food_type in FOOD_XP:
            self.spawn_petals(8)
        self.award_xp(FOOD_XP.get(food_type, XP_FEED))
        return True

    def toss_toy(self, toy_type: str = "ball") -> bool:
        if self.state == STATE_SLEEP or toy_type not in TOY_TYPES:
            return False
        self._save_walk_state(pause_to_stand=True)
        if self.action is None:
            self.state_before_action = self.state
        self.food_type = None
        self.food_ticks_left = 0
        if self.config.pet_style == "photo":
            self.toy = {
                "kind": toy_type,
                "x": 63.0,
                "y": 14.0,
                "vx": -0.35,
                "vy": -2.4,
                "angle": 0.0,
                "bounces": 0.0,
                "life": float(TOY_TICKS),
            }
        else:
            self.toy = {
                "kind": toy_type,
                "x": 54.0,
                "y": -28.0,
                "vx": -1.35,
                "vy": -1.6,
                "angle": 0.0,
                "bounces": 0.0,
                "life": float(TOY_TICKS),
            }
        self.action = "toy"
        self.action_ticks_left = TOY_TICKS
        self.set_mood(MOOD_EXCITED, 180)
        self.impulse_squash(0.94, 1.07)
        self.sound.play("toy")
        self.award_xp(XP_PLAY)
        return True

    def trigger_action(self, name: str, ticks: Optional[int] = None) -> bool:
        if self.state == STATE_SLEEP:
            return False
        if ticks is None:
            ticks = {
                "dance": DANCE_TICKS,
                "yawn": YAWN_TICKS,
                "bubbles": BUBBLES_TICKS,
                "namaskaram": NAMASKARAM_TICKS,
                "spin": SPIN_TICKS,
            }.get(name, GESTURE_TICKS)
        if self.action is None:
            self.state_before_action = self.state
        self._save_walk_state(pause_to_stand=True)
        self.action = name
        self.action_ticks_left = ticks
        if name == "dance":
            self.set_mood(MOOD_EXCITED, ticks)
        elif name == "yawn":
            self.set_mood(MOOD_SLEEPY, ticks)
        elif name == "namaskaram":
            self.set_mood(MOOD_HAPPY, ticks)
            self.spawn_petals(10)
            self.spawn_sparkles(6)
        elif name == "spin":
            self.set_mood(MOOD_EXCITED, ticks)
            self.impulse_squash(0.92, 1.10)
            self.spawn_sparkles(6)
        self._reset_idle_timer()
        if name in ("spray", "trumpet", "wave", "flap", "reminder", "dance", "yawn", "bubbles", "namaskaram", "spin"):
            self.sound.play(name)
        if name in ("dance", "bubbles", "spray", "trumpet", "wave", "flap", "namaskaram", "spin"):
            self.award_xp(XP_PLAY)
        return True

    def start_reaction(self, reaction: str, text: Optional[str] = None) -> None:
        if reaction not in ("happy", "surprise"):
            self.action = None
            self.action_ticks_left = 0
            self.food_type = None
            self.food_ticks_left = 0
            self.state_before_action = None

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.idle_time_ticks = 0
        self.reaction = reaction
        self.reaction_text = text

        durations = {
            "surprise": SURPRISE_TICKS,
            "trunk_tickled": TRUNK_REACTION_TICKS,
            "ear_tickled": EAR_REACTION_TICKS,
            "head_tickled": HEAD_REACTION_TICKS,
            "body_tickled": BODY_REACTION_TICKS,
            "tail_tickled": TAIL_REACTION_TICKS,
            "foot_tapped": FOOT_REACTION_TICKS,
        }
        self.reaction_ticks_left = durations.get(reaction, REACTION_TICKS)
        if reaction == "happy":
            self.spawn_hearts(3)
            self.sound.play("gajjelu_step")

    def start_focus(self, minutes: int = 25, mode: str = FocusTimer.MODE_FOCUS) -> None:
        self._save_walk_state(pause_to_stand=False)
        saved_walk = (
            self._resume_walk_after_reminder,
            self._saved_auto_walking,
            self._saved_one_shot_target,
        )
        if self.state == STATE_SLEEP:
            self.wake_up()
        self.reminders.dismiss()
        self.focus.start(minutes, mode=mode)
        self.sit()
        (
            self._resume_walk_after_reminder,
            self._saved_auto_walking,
            self._saved_one_shot_target,
        ) = saved_walk
        msg = f"Focus: {minutes}m" if mode == FocusTimer.MODE_FOCUS else f"Break: {minutes}m"
        self.start_reaction("head_tickled", msg)
        self.sound.play("start")

    def stop_focus(self) -> None:
        self.focus.stop()
        self.start_reaction("head_tickled", "Timer stopped")
        self.sound.play("stop")
        self._resume_walk_after_reminder_now()

    def _pause_walk_for_reminder(self) -> None:
        """Pause gracefully while asking for water/break so it resumes right after."""
        self._save_walk_state(pause_to_stand=True)

    def _resume_walk_after_reminder_now(self, repick_corner: bool = False) -> None:
        """Resume saved walking once every active interruption has finished."""
        if not self._resume_walk_after_reminder:
            return
        if (
            self.dragging
            or self.state == STATE_SLEEP
            or self.reminders.prompt_active
            or self.focus.is_focusing
            or self.action is not None
            or self.follow_mouse
            or self.fetch_target is not None
        ):
            return
        self._resume_walk_after_reminder = False
        self.auto_walking = self._saved_auto_walking
        self.one_shot_target = self._saved_one_shot_target
        self._saved_auto_walking = False
        self._saved_one_shot_target = None
        if repick_corner and self.auto_walking and self.one_shot_target is None:
            self._pick_resume_corner()
        target = self.one_shot_target or (
            self.walk_waypoints[self.walk_index]
            if self.auto_walking and self.walk_waypoints
            else None
        )
        if target is not None:
            self._face_toward(target[0] - self.x, target[1] - self.y)
        self.patrol_pause_ticks = 0
        self.walk_stop_phase = 0.0
        self.state = STATE_WALK

    def start_water_reminder(self, notify: bool = True) -> None:
        self._pause_walk_for_reminder()
        self.reminders.trigger(notify=notify, kind=WaterReminderController.KIND_WATER)
        if self.state == STATE_SLEEP:
            self.wake_up()
        self.sound.play("reminder")
        self.impulse_squash(0.95, 1.06)

    def confirm_reminder(self) -> None:
        if self.reminders.prompt_kind == WaterReminderController.KIND_BREAK:
            self.reminders.confirm_break_done()
            self.set_mood(MOOD_HAPPY, 220)
            self.impulse_squash(0.92, 1.10)
            self.start_eye_break(EYE_BREAK_SECONDS)
            self.start_reaction("happy", "Look 20ft away!")
            self.spawn_sparkles(6)
            self.sound.play("click")
            self.award_xp(XP_BREAK)
            self._resume_walk_after_reminder_now()
        else:
            self.confirm_drank_water()

    def confirm_drank_water(self) -> tuple[int, int, bool]:
        count, goal, hit_goal = self.reminders.confirm_drank()
        streak = self.config.current_streak(self.config.water_date)
        milestone_hit = hit_goal and streak in STREAK_MILESTONES
        self.set_mood(MOOD_EXCITED if hit_goal else MOOD_HAPPY, 360)
        self.impulse_squash(0.90, 1.13)
        if milestone_hit:
            msg = f"{streak}d streak! {count}/{goal}"
        elif hit_goal:
            msg = f"Goal hit! {count}/{goal}!"
        else:
            msg = f"Yay! {count}/{goal} cups"
        self.start_reaction("happy", msg)
        self.spawn_sparkles(12 if milestone_hit else (10 if hit_goal else 6))
        if hit_goal:
            self.spawn_confetti(32 if milestone_hit else 24)
            self.spawn_petals(28 if milestone_hit else 20)
            self.sound.play("focus_done")
            self.sound.play("gajjelu_step")
        else:
            self.sound.play("click")
        self.award_xp(XP_WATER)
        self.undo_ticks_left = 100  # 4 s undo window
        self.undo_xp_granted = XP_WATER
        self._resume_walk_after_reminder_now()
        return (count, goal, hit_goal)

    def undo_water_log(self) -> tuple[int, int]:
        """Revert the most recent water log during the 4 s Undo window."""
        self.undo_ticks_left = 0
        count, goal = self.reminders.undo_last_water()
        if self.undo_xp_granted > 0:
            self.config.pet_xp = max(0, self.config.pet_xp - self.undo_xp_granted)
            self.undo_xp_granted = 0
        self.start_reaction("head_tickled", f"Undone ({count}/{goal})")
        return (count, goal)

    def advance_onboarding(self) -> bool:
        """Advance first-run tip tour. Returns True when tour completes."""
        if self.onboarding_step is None:
            return True
        if self.onboarding_step >= 2:
            self.onboarding_step = None
            self.config.onboarding_done = True
            return True
        self.onboarding_step += 1
        return False

    def replay_onboarding(self) -> None:
        self.onboarding_step = 0
        self.config.onboarding_done = False

    def effective_opacity(self) -> float:
        base = 0.45 if self.ghost_mode else self.config.opacity
        return max(0.0, min(1.0, base * self.window_alpha))

    def snooze_water_reminder(self) -> int:
        minutes = self.reminders.snooze()
        self.start_reaction("head_tickled", f"Later ({minutes}m)")
        self._resume_walk_after_reminder_now()
        return minutes

    # ------------------------------------------------------------------
    # Particles
    # ------------------------------------------------------------------
    def spawn_hearts(self, count: int = 3) -> None:
        for _ in range(count):
            self.hearts.append(
                {
                    "x": self._rng.uniform(-16.0, 20.0),
                    "y": self._rng.uniform(-18.0, -6.0),
                    "vx": self._rng.uniform(-0.18, 0.18),
                    "vy": self._rng.uniform(-0.55, -0.35),
                    "life": float(HEART_TICKS + self._rng.randint(-5, 8)),
                }
            )

    def spawn_sparkles(self, count: int = 6) -> None:
        for _ in range(count):
            angle = self._rng.uniform(0.0, 2 * math.pi)
            speed = self._rng.uniform(0.45, 1.15)
            self.sparkles.append(
                {
                    "x": self._rng.uniform(-18.0, 24.0),
                    "y": self._rng.uniform(-28.0, 0.0),
                    "vx": math.cos(angle) * speed,
                    "vy": math.sin(angle) * speed - 0.35,
                    "life": float(SPARKLE_TICKS + self._rng.randint(-6, 6)),
                    "size": self._rng.uniform(2.2, 4.0),
                }
            )

    def spawn_confetti(self, count: int = 20) -> None:
        for _ in range(count):
            self.confetti.append(
                {
                    "x": self._rng.uniform(-12.0, 22.0),
                    "y": self._rng.uniform(-34.0, -18.0),
                    "vx": self._rng.uniform(-1.6, 1.6),
                    "vy": self._rng.uniform(-2.2, -0.6),
                    "angle": self._rng.uniform(0.0, math.pi * 2),
                    "spin": self._rng.uniform(-0.25, 0.25),
                    "color": self._rng.choice(CONFETTI_COLORS),
                    "life": float(CONFETTI_TICKS + self._rng.randint(-12, 12)),
                }
            )

    def spawn_petals(self, count: int = 16) -> None:
        """Shower drifting marigold-orange and jasmine-white temple flower petals."""
        palette = (
            (0.99, 0.58, 0.10),  # Marigold bright orange
            (0.98, 0.72, 0.16),  # Golden marigold
            (0.99, 0.98, 0.92),  # Jasmine white
            (0.98, 0.93, 0.80),  # Soft cream jasmine
        )
        for _ in range(count):
            self.petals.append(
                {
                    "x": self._rng.uniform(-44.0, 46.0),
                    "y": self._rng.uniform(-62.0, -34.0),
                    "vx": self._rng.uniform(-0.45, 0.45),
                    "vy": self._rng.uniform(0.32, 0.68),
                    "sway_phase": self._rng.uniform(0.0, math.pi * 2),
                    "angle": self._rng.uniform(0.0, math.pi * 2),
                    "spin": self._rng.uniform(-0.10, 0.10),
                    "size": self._rng.uniform(2.6, 4.2),
                    "color": self._rng.choice(palette),
                    "life": float(self._rng.randint(85, 130)),
                }
            )

    def _spawn_dust_puff(self) -> None:
        dx = -36.0 if self.config.pet_style == "photo" else -20.0
        self.dust_puffs.append(
            {
                "x": self._rng.uniform(dx - 6.0, dx + 6.0),
                "y": 46.0 + self._rng.uniform(-1.5, 1.5),
                "vx": self._rng.uniform(-0.55, -0.2),
                "vy": self._rng.uniform(-0.25, -0.05),
                "r": self._rng.uniform(2.0, 3.5),
                "life": 18.0,
            }
        )

    def _spawn_note(self) -> None:
        nx, ny = (44.0, -48.0) if self.config.pet_style == "photo" else (38.0, -44.0)
        self.notes.append(
            {
                "x": nx + self._rng.uniform(-3.0, 4.0),
                "y": ny + self._rng.uniform(-3.0, 3.0),
                "vx": self._rng.uniform(0.15, 0.45),
                "vy": self._rng.uniform(-0.8, -0.45),
                "glyph": self._rng.choice(("\u266A", "\u266B")),
                "life": 36.0,
            }
        )

    def _spawn_soap_bubble(self) -> None:
        bx, by = (45.0, -41.0) if self.config.pet_style == "photo" else (43.0, -34.0)
        self.soap_bubbles.append(
            {
                "x": bx + self._rng.uniform(-2.0, 2.0),
                "y": by + self._rng.uniform(-2.0, 2.0),
                "vx": self._rng.uniform(0.25, 0.85),
                "vy": self._rng.uniform(-0.95, -0.4),
                "r": self._rng.uniform(2.6, 5.2),
                "life": 52.0,
            }
        )

    # ------------------------------------------------------------------
    # Idle autonomy
    # ------------------------------------------------------------------
    def start_idle_reaction(self) -> None:
        self.idle_reaction_ticks = self._rng.randint(
            IDLE_REACTION_MIN_TICKS, IDLE_REACTION_MAX_TICKS
        )
        if self.time_period == TIME_MORNING:
            choices = ["ear", "ear", "trunk"]
        elif self.time_period == TIME_EVENING:
            choices = ["ear", "trunk", "trunk"]
        elif self.time_period == TIME_NIGHT:
            choices = ["trunk"]
        elif self.mood == MOOD_HAPPY:
            choices = ["ear", "ear", "trunk"]
        elif self.mood == MOOD_EXCITED:
            choices = ["ear", "trunk", "trunk"]
        else:
            choices = ["ear", "trunk", "tail"]

        roll = self._rng.random()
        if self.mood == MOOD_EXCITED and "trunk" in choices and roll < 0.70:
            choices = ["trunk"] * 3 + [c for c in choices if c != "trunk"]
        elif self.mood == MOOD_HAPPY and "ear" in choices and roll < 0.70:
            choices = ["ear"] * 3 + [c for c in choices if c != "ear"]

        if self.last_interaction != INTERACTION_NONE and self.last_interaction_ticks > 0:
            if self.last_interaction == INTERACTION_EAR:
                choices = [c for c in choices if c != "ear"] or choices
            elif self.last_interaction == INTERACTION_TRUNK:
                choices = [c for c in choices if c != "trunk"] or choices

        if self.last_idle_reaction_type in choices and len(set(choices)) > 1:
            choices = [c for c in choices if c != self.last_idle_reaction_type] or choices

        self.idle_reaction_type = self._rng.choice(choices)
        self.last_idle_reaction_type = self.idle_reaction_type

    # ------------------------------------------------------------------
    # Main simulation tick
    # ------------------------------------------------------------------
    def tick(self) -> bool:
        self.frame += 1
        moved = False

        # Smooth start/stop walk easing for articulated photo rig (0 = stand, 1 = full stride)
        wb_target = 1.0 if self.state == STATE_WALK and not self.dragging else 0.0
        self.walk_blend += (wb_target - self.walk_blend) * (0.16 if wb_target > 0.5 else 0.20)
        if abs(wb_target - self.walk_blend) < 0.015:
            self.walk_blend = wb_target

        # Smooth elastic squash/stretch & smooth horizontal turn transition
        self.scale_x += (1.0 - self.scale_x) * 0.22
        self.scale_y += (1.0 - self.scale_y) * 0.22
        target_facing = float(self.direction)
        self.facing_scale += (target_facing - self.facing_scale) * 0.28
        if abs(target_facing - self.facing_scale) < 0.02:
            self.facing_scale = target_facing

        # Smooth multi-angle turn: face user (0.0) when calm/sitting/reminding, turn side (1.0) when walking/playing
        side_activity = (
            self.state == STATE_WALK
            or self.fetch_target is not None
            or self.follow_mouse
            or self.action in ("toy", "eat", "spray", "bubbles", "trumpet", "wave", "flap", "dance")
        )
        angle_target = 0.0 if (self.reminders.prompt_active or self.onboarding_step is not None) else (1.0 if side_activity else 0.0)
        self.facing_angle += (angle_target - self.facing_angle) * 0.20
        if abs(angle_target - self.facing_angle) < 0.02:
            self.facing_angle = angle_target

        # Smooth window fade (F9 hide/show) & bubble/hover fades
        self.window_alpha += (self.fade_target - self.window_alpha) * 0.28
        if abs(self.fade_target - self.window_alpha) < 0.02:
            self.window_alpha = self.fade_target

        has_bubble = bool(
            self.reminders.prompt_active
            or self.reaction_text
            or self.undo_ticks_left > 0
            or self.onboarding_step is not None
        )
        b_target = 1.0 if has_bubble else 0.0
        self.bubble_alpha += (b_target - self.bubble_alpha) * 0.30
        if abs(b_target - self.bubble_alpha) < 0.02:
            self.bubble_alpha = b_target

        if self.pointer_hovering and not self.dragging and not self.ghost_mode:
            self.hover_ticks = min(60, self.hover_ticks + 1)
            self.hover_alpha = min(1.0, self.hover_alpha + 0.16)
        else:
            self.hover_ticks = 0
            self.hover_alpha = max(0.0, self.hover_alpha - 0.14)
            if self.hover_alpha <= 0.01:
                self.hovered_part = None
                self.hovered_quick_btn = None

        if self.undo_ticks_left > 0:
            self.undo_ticks_left -= 1
            if self.undo_ticks_left <= 0:
                self.undo_xp_granted = 0

        if self.toy_bump_ticks > 0:
            self.toy_bump_ticks -= 1

        if self.wake_stretch_ticks > 0:
            self.wake_stretch_ticks -= 1

        # Patrol corner pause: breathe, blink & look around briefly before walking to next corner
        if self.patrol_pause_ticks > 0:
            self.patrol_pause_ticks -= 1
            if self.patrol_pause_ticks <= 0 and self.auto_walking and not self.dragging and not self.focus.is_focusing:
                self.walk_index = (self.walk_index + 1) % len(self.walk_waypoints)
                nxt = self.walk_waypoints[self.walk_index]
                self._face_toward(nxt[0] - self.x, nxt[1] - self.y)
                self.state = STATE_WALK

        # Focus timer completion
        finished_dur_min = int(round(self.focus.duration_sec / 60.0)) if self.focus.is_focusing else 0
        finished_mode = self.focus.poll_completed()
        if finished_mode is not None:
            if finished_mode == FocusTimer.MODE_FOCUS:
                if finished_dur_min > 0:
                    self.config.lifetime_focus_minutes += finished_dur_min
                self.sound.play("focus_done")
                self.sound.play("gajjelu_step")
                self.spawn_confetti(24)
                self.spawn_petals(20)
                self.spawn_sparkles(10)
                self.set_mood(MOOD_EXCITED, 360)
                self.start_reaction("happy", "Focus done! Break?")
                self.reminders.send_notification("Focus complete!", "Nice work! Time for a short break.")
                self.award_xp(XP_FOCUS)
                if self.config.post_focus_water_nudge and not self.reminders.paused:
                    self.reminders.trigger(notify=False, kind=WaterReminderController.KIND_WATER)
                    self.reminders.text = "Focus done! Sip water?"
                else:
                    self._resume_walk_after_reminder_now()
            else:
                self.sound.play("wake")
                self.spawn_sparkles(6)
                self.start_reaction("happy", "Break over!")
                self.reminders.send_notification("Break over!", "Ready for your next focus session?")
                self._resume_walk_after_reminder_now()

        # 20-20-20 visual eye-break countdown
        if self.eye_break_ticks_left > 0:
            self.eye_break_ticks_left -= 1
            if self.eye_break_ticks_left <= 0:
                self.sound.play("wake")
                self.spawn_sparkles(8)
                self.start_reaction("happy", "Eyes refreshed!")

        if self.music_bobbing and self.frame % 48 == 0 and len(self.notes) < 3:
            self._spawn_note()

        # Scheduled water & break reminders
        busy = self.action is not None or self.reaction is not None or self.dragging
        due_kind = self.reminders.poll_due_kind(
            busy=busy,
            sleeping=(self.state == STATE_SLEEP),
            focusing=self.focus.is_focusing,
        )
        if due_kind is not None:
            self._pause_walk_for_reminder()
            self.reminders.trigger(notify=True, kind=due_kind)
            self.sound.play("reminder")
            self.impulse_squash(0.95, 1.06)
        if self.reminders.tick_prompt(sleeping=(self.state == STATE_SLEEP)):
            self._resume_walk_after_reminder_now()

        # Periodic time-of-day mood check
        self.time_check_ticks -= 1
        if self.time_check_ticks <= 0:
            self.time_check_ticks = TIME_CHECK_INTERVAL_TICKS
            new_period = compute_time_period(self._hour_fn())
            if new_period != self.time_period:
                self.time_period = new_period
                if new_period == TIME_NIGHT:
                    self.set_mood(MOOD_SLEEPY, 0)
                elif new_period == TIME_MORNING:
                    self.set_mood(MOOD_EXCITED, 0)
                else:
                    self.set_mood(MOOD_NEUTRAL, 0)

        if self.mood_ticks > 0:
            self.mood_ticks -= 1
            if self.mood_ticks <= 0:
                self.mood_ticks = 0
                self.mood = MOOD_SLEEPY if self.time_period == TIME_NIGHT else MOOD_NEUTRAL

        if self.last_interaction_ticks > 0:
            self.last_interaction_ticks -= 1
            if self.last_interaction_ticks <= 0:
                self.last_interaction = INTERACTION_NONE

        if self.interaction_cooldown_ticks > 0:
            self.interaction_cooldown_ticks -= 1

        # Idle tracking & autonomous fidgets
        is_calm_idle = (
            self.state == STATE_STAND
            and not self.dragging
            and not self.focus.is_focusing
            and self.action is None
            and self.food_type is None
            and self.reaction is None
            and self.idle_reaction_ticks <= 0
            and self.walk_stop_phase == 0.0
        )
        if is_calm_idle:
            self.idle_time_ticks += 1
            if self.interaction_cooldown_ticks <= 0:
                self.next_idle_reaction -= 1
                if self.next_idle_reaction <= 0:
                    self.start_idle_reaction()
                    self.next_idle_reaction = self._rng.randint(
                        IDLE_INTERVAL_MIN_TICKS, IDLE_INTERVAL_MAX_TICKS
                    )
        else:
            self.idle_time_ticks = 0

        if self.idle_reaction_ticks > 0:
            self.idle_reaction_ticks -= 1
            if self.idle_reaction_ticks <= 0:
                self.idle_reaction_ticks = 0
                self.idle_reaction_type = None
                self.next_idle_reaction = self._rng.randint(
                    IDLE_INTERVAL_MIN_TICKS, IDLE_INTERVAL_MAX_TICKS
                )

        if self.reaction_ticks_left > 0:
            self.reaction_ticks_left -= 1
            if self.reaction_ticks_left <= 0:
                self.reaction_ticks_left = 0
                self.reaction = None
                self.reaction_text = None
                self.idle_reaction_ticks = 0
                self.idle_reaction_type = None

        # Active gesture / feeding / toy countdown
        if self.action is not None:
            self.action_ticks_left -= 1

            if self.action == "eat" and self.food_ticks_left > 0:
                self.food_ticks_left -= 1
                if self.food_ticks_left <= 0:
                    eaten = self.food_type
                    self.food_ticks_left = 0
                    self.food_type = None
                    self.set_mood(MOOD_HAPPY, 300)
                    self.impulse_squash(0.93, 1.09)
                    self.start_reaction("happy", FOOD_MESSAGES.get(eaten or "", "Yummy!"))
                    self.spawn_sparkles(8 if eaten in FOOD_XP else 5)

            if self.action == "spray" and self.frame % 2 == 0:
                sx, sy = (45.0, -40.0) if self.config.pet_style == "photo" else (42.0, -34.0)
                self.droplets.append(
                    {
                        "x": sx + self._rng.uniform(-2.0, 2.0),
                        "y": sy + self._rng.uniform(-2.0, 2.0),
                        "vx": self._rng.uniform(1.8, 3.8),
                        "vy": self._rng.uniform(-2.2, 0.5),
                        "life": 35.0,
                        "r": self._rng.uniform(1.8, 2.8),
                    }
                )

            if self.action == "trumpet" and self.frame % 14 == 0:
                self._spawn_note()

            if self.action == "dance" and self.frame % 16 == 0:
                self._spawn_note()
                self.sound.play("gajjelu_step")
                if self.frame % 32 == 0:
                    self.spawn_sparkles(2)

            if self.action == "bubbles" and self.frame % 8 == 0:
                self._spawn_soap_bubble()

            if self.action == "toy":
                self._step_toy()

            if self.action_ticks_left <= 0:
                finished_action = self.action
                self.action = None
                self.toy = None
                if finished_action == "dance":
                    self.spawn_sparkles(5)
                if self.state_before_action is not None and not self.dragging:
                    prev = self.state_before_action
                    if prev == STATE_WALK:
                        self.state = STATE_STAND
                    else:
                        self.state = prev
                    if prev == STATE_SLEEP:
                        self.sound.play("wake")
                self.state_before_action = None
                self._reset_idle_timer()
                self._resume_walk_after_reminder_now()

        # Blinking & smooth eyelid transition (with occasional natural quick double-blink!)
        if self.reaction is not None or self.state == STATE_SLEEP or self.action == "yawn":
            self.blink = False
            self.blink_ticks = 0
            self._pending_double_blink = False
        elif self.blink_ticks > 0:
            self.blink_ticks -= 1
            if self.blink_ticks <= 0:
                self.blink = False
                if self._pending_double_blink:
                    self._pending_double_blink = False
                    self.next_blink_ticks = 5  # Quick natural second blink!
                else:
                    self.next_blink_ticks = self._next_blink_interval()
        else:
            self.next_blink_ticks -= 1
            if self.next_blink_ticks <= 0:
                self.blink = True
                self.blink_ticks = BLINK_DURATION_TICKS
                if self._rng.random() < 0.22:
                    self._pending_double_blink = True

        lid_target = 1.0 if (self.state == STATE_SLEEP or self.action == "yawn" or self.blink) else 0.0
        lid_speed = 0.52 if self.blink else 0.24
        self.eyelid_close += (lid_target - self.eyelid_close) * lid_speed
        if abs(lid_target - self.eyelid_close) < 0.03:
            self.eyelid_close = lid_target

        # Walk-stop settling
        if self.state == STATE_STAND and self.walk_stop_phase != 0.0:
            target_phase = round(self.walk_stop_phase / math.pi) * math.pi
            delta = target_phase - self.walk_stop_phase
            self.walk_stop_phase += delta * 0.22
            if abs(delta) < 0.025:
                self.walk_stop_phase = 0.0
                self.leg_phase = 0.0

        # Follow-mouse cursor chasing
        if self.follow_mouse and not self.dragging and self.cursor_screen_pos is not None:
            cx, cy = self.cursor_screen_pos
            tx, ty = self.geometry.clamp_to_screen(
                cx - self.geometry.origin_x,
                cy - self.geometry.origin_y,
                self.screen_w,
                self.screen_h,
                self.screen_x,
                self.screen_y,
                bottom_margin=self.config.bottom_margin,
                edge_margin=self.config.edge_margin,
            )
            dist = math.hypot(tx - self.x, ty - self.y)
            stop_dist = 42.0 * self.geometry.scale
            if dist > stop_dist:
                if self.state != STATE_WALK:
                    self.state = STATE_WALK
                follow_speed = max(1.6, self.config.walk_speed * 2.2)
                if self.config.pet_style == "photo":
                    self.leg_phase += (follow_speed / max(self.geometry.scale, 0.5)) * 0.292
                    q = int((self.leg_phase / (math.pi * 0.5)) % 4)
                    if q != self._last_footfall_quarter:
                        self._last_footfall_quarter = q
                        self.sound.play("gajjelu_step")
                        if q in (0, 2):
                            self._spawn_dust_puff()
                else:
                    self.leg_phase += WALK_LEG_SWING * 1.4
                self.x += follow_speed * (tx - self.x) / dist
                self.y += follow_speed * (ty - self.y) / dist
                self._face_toward(tx - self.x, ty - self.y)
                moved = True
                self._step_particles()
                return moved
            elif self.state == STATE_WALK:
                self.walk_stop_phase = self.leg_phase
                self.state = STATE_STAND

        # Patrol / Go Home / Fetch walking
        if self.state == STATE_WALK and not self.dragging:
            is_fetch = self.fetch_target is not None
            speed = max(2.2, self.config.walk_speed * 3.0) if is_fetch else self.config.walk_speed
            if self.config.pet_style == "photo":
                # Lock angular leg gait directly to ground pixels moved so planted soles NEVER slide!
                self.leg_phase += (speed / max(self.geometry.scale, 0.5)) * 0.292
            else:
                self.leg_phase += WALK_LEG_SWING * (1.8 if is_fetch else max(0.5, min(2.0, speed / 0.65)))
            target: Optional[tuple[float, float]] = None
            if is_fetch:
                target = self.fetch_target
            elif self.one_shot_target is not None:
                target = self.one_shot_target
            elif self.auto_walking and self.walk_waypoints:
                target = self.walk_waypoints[self.walk_index]

            if target is not None:
                dx = target[0] - self.x
                dy = target[1] - self.y
                dist = math.hypot(dx, dy)
                if dist <= speed:
                    self.x, self.y = target
                    moved = True
                    if is_fetch:
                        self.finish_fetch()
                    elif self.one_shot_target is not None:
                        self.one_shot_target = None
                        self.walk_stop_phase = self.leg_phase
                        self.state = STATE_STAND
                        self.direction = -1
                        self.impulse_squash(1.06, 0.94)
                    elif self.auto_walking:
                        # Pause naturally at each patrol corner to breathe, blink & look around
                        self.walk_stop_phase = self.leg_phase
                        self.state = STATE_STAND
                        self.patrol_pause_ticks = self._rng.randint(65, 120)
                        if self._rng.random() < 0.45:
                            self.idle_reaction_type = self._rng.choice(("trunk", "ear"))
                            self.idle_reaction_ticks = self._rng.randint(28, 46)
                else:
                    self.x += speed * dx / dist
                    self.y += speed * dy / dist
                    moved = True
                    self._face_toward(dx, dy)
                    if self.config.pet_style == "photo":
                        q = int((self.leg_phase / (math.pi * 0.5)) % 4)
                        if q != self._last_footfall_quarter:
                            self._last_footfall_quarter = q
                            self.sound.play("gajjelu_step")
                            if q in (0, 2):
                                self._spawn_dust_puff()
                    elif self.frame - self.last_walk_sound_frame >= WALK_SOUND_INTERVAL_FRAMES:
                        self.sound.play("walk")
                        self.last_walk_sound_frame = self.frame
                        self._spawn_dust_puff()

        self._step_particles()
        return moved

    def _step_toy(self) -> None:
        if self.toy is None:
            return
        tx = float(self.toy["x"])
        ty = float(self.toy["y"])
        vx = float(self.toy["vx"])
        vy = float(self.toy["vy"]) + 0.22
        tx += vx
        ty += vy

        floor_y = 41.0
        if ty > floor_y:
            ty = floor_y
            vy = -abs(vy) * 0.68
            vx *= 0.92
            self.toy["bounces"] = float(self.toy["bounces"]) + 1.0
            if float(self.toy["bounces"]) <= 3.0:
                self.sound.play("toy")

        # Elephant playfully bumps the toy back up with its trunk!
        if self.config.pet_style == "photo":
            if 48.0 <= tx <= 63.0 and ty >= 22.0 and vx < 0:
                vx = self._rng.uniform(0.35, 0.70)
                vy = -self._rng.uniform(2.6, 3.3)
                self.toy_bump_ticks = 14
                self.impulse_squash(0.94, 1.08)
                self.spawn_sparkles(3)
                self.sound.play("toy")
            if tx > 64.0:
                tx = 64.0
                vx = -abs(vx) * 0.85
            elif tx < 48.0:
                tx = 48.0
                vx = abs(vx) * 0.85
        else:
            if 30.0 <= tx <= 46.0 and ty >= 24.0 and vx < 0:
                vx = self._rng.uniform(0.65, 1.15)
                vy = -self._rng.uniform(2.8, 3.8)
                self.toy_bump_ticks = 14
                self.impulse_squash(0.92, 1.10)
                self.spawn_sparkles(3)
                self.sound.play("toy")
            if tx > 58.0:
                tx = 58.0
                vx = -abs(vx) * 0.85

        self.toy["x"] = tx
        self.toy["y"] = ty
        self.toy["vx"] = vx
        self.toy["vy"] = vy
        self.toy["angle"] = float(self.toy["angle"]) + vx * 0.14
        self.toy["life"] = float(self.toy["life"]) - 1.0
        if float(self.toy["life"]) <= 0:
            self.toy = None
            self.set_mood(MOOD_HAPPY, 220)
            self.start_reaction("happy", "Fun!")

    def _step_particles(self) -> None:
        self.droplets = [
            {**d, "x": d["x"] + d["vx"], "y": d["y"] + d["vy"], "vy": d["vy"] + 0.15, "life": d["life"] - 1}
            for d in self.droplets
            if d["life"] - 1 > 0
        ]
        self.hearts = [
            {**h, "x": h["x"] + h["vx"], "y": h["y"] + h["vy"], "life": h["life"] - 1}
            for h in self.hearts
            if h["life"] - 1 > 0
        ]
        self.sparkles = [
            {**s, "x": s["x"] + s["vx"], "y": s["y"] + s["vy"], "vy": s["vy"] + 0.03, "life": s["life"] - 1}
            for s in self.sparkles
            if s["life"] - 1 > 0
        ]
        self.dust_puffs = [
            {**p, "x": p["x"] + p["vx"], "y": p["y"] + p["vy"], "r": p["r"] + 0.14, "life": p["life"] - 1}
            for p in self.dust_puffs
            if p["life"] - 1 > 0
        ]
        self.notes = [
            {**n, "x": float(n["x"]) + float(n["vx"]) + math.sin(self.frame * 0.2) * 0.15, "y": float(n["y"]) + float(n["vy"]), "life": float(n["life"]) - 1}
            for n in self.notes
            if float(n["life"]) - 1 > 0
        ]
        self.soap_bubbles = [
            {**b, "x": b["x"] + b["vx"] + math.sin(self.frame * 0.14 + b["r"]) * 0.18, "y": b["y"] + b["vy"], "r": b["r"] + 0.03, "life": b["life"] - 1}
            for b in self.soap_bubbles
            if b["life"] - 1 > 0
        ]
        self.confetti = [
            {
                **c,
                "x": float(c["x"]) + float(c["vx"]),
                "y": float(c["y"]) + float(c["vy"]),
                "vy": float(c["vy"]) + 0.09,
                "vx": float(c["vx"]) * 0.985,
                "angle": float(c["angle"]) + float(c["spin"]),
                "life": float(c["life"]) - 1,
            }
            for c in self.confetti
            if float(c["life"]) - 1 > 0
        ]
        self.petals = [
            {
                **p,
                "x": float(p["x"]) + float(p["vx"]) + math.sin(self.frame * 0.08 + float(p["sway_phase"])) * 0.35,
                "y": float(p["y"]) + float(p["vy"]),
                "angle": float(p["angle"]) + float(p["spin"]),
                "life": float(p["life"]) - 1,
            }
            for p in self.petals
            if float(p["life"]) - 1 > 0
        ]
