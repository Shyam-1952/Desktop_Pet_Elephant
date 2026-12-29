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
    EAR_REACTION_TICKS,
    FEED_TICKS,
    FOOD_TYPES,
    FOOD_VISIBLE_TICKS,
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
    REACTION_TICKS,
    SLEEPY_BLINK_MAX_TICKS,
    SLEEPY_BLINK_MIN_TICKS,
    SPARKLE_TICKS,
    STATE_SIT,
    STATE_SLEEP,
    STATE_STAND,
    STATE_WALK,
    SURPRISE_TICKS,
    TAIL_REACTION_TICKS,
    TIME_CHECK_INTERVAL_TICKS,
    TIME_DAY,
    TIME_EVENING,
    TIME_MORNING,
    TIME_NIGHT,
    TRUNK_REACTION_TICKS,
    VALID_MOODS,
    WALK_LEG_SWING,
    WALK_SOUND_INTERVAL_FRAMES,
)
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
    """Encapsulates all pet animation, interaction, patrol, and particle state."""

    def __init__(
        self,
        config: PetConfig,
        geometry: PetGeometry,
        screen_w: int,
        screen_h: int,
        sound: Optional[SoundManager] = None,
        reminders: Optional[WaterReminderController] = None,
        rng: Optional[random.Random] = None,
        hour_fn: Optional[Callable[[], int]] = None,
    ) -> None:
        self.config = config
        self.geometry = geometry
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.sound = sound or SoundManager(enabled=False)
        self.reminders = reminders or WaterReminderController(config)
        self._rng = rng or random.Random()
        self._hour_fn = hour_fn or (lambda: datetime.datetime.now().hour)

        # Position & patrol
        self.walk_waypoints = self.geometry.compute_waypoints(screen_w, screen_h)
        self.home = self.walk_waypoints[0]
        if (
            config.remember_position
            and config.last_x is not None
            and config.last_y is not None
        ):
            self.x, self.y = self.geometry.clamp_to_screen(
                float(config.last_x), float(config.last_y), screen_w, screen_h
            )
        else:
            self.x, self.y = self.home

        self.direction = -1
        self.state = STATE_STAND
        self.auto_walking = False
        self.one_shot_target: Optional[tuple[float, float]] = None
        self.walk_index = 0
        self.dragging = False

        # Animation clocks & physics
        self.frame = 0
        self.leg_phase = 0.0
        self.walk_stop_phase = 0.0
        self.last_walk_sound_frame = 0

        # Smooth squash & stretch (1.0, 1.0 = neutral)
        self.scale_x = 1.0
        self.scale_y = 1.0

        # Blinking
        self.blink = False
        self.blink_ticks = 0
        self.next_blink_ticks = self._next_blink_interval()

        # Mood & time-of-day
        self.time_period = compute_time_period(self._hour_fn())
        self.time_check_ticks = TIME_CHECK_INTERVAL_TICKS
        self.mood = MOOD_SLEEPY if self.time_period == TIME_NIGHT else (
            MOOD_EXCITED if self.time_period == TIME_MORNING else MOOD_NEUTRAL
        )
        self.mood_ticks = 0

        # Actions, feeding, reactions
        self.action: Optional[str] = None
        self.action_ticks_left = 0
        self.state_before_action: Optional[str] = None
        self.food_type: Optional[str] = None
        self.food_ticks_left = 0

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

        # Subtle hover gaze offset (normalized -1..1)
        self.hover_x = 0.0
        self.hover_y = 0.0

        # Particles
        self.droplets: list[dict[str, float]] = []
        self.hearts: list[dict[str, float]] = []
        self.sparkles: list[dict[str, float]] = []
        self.dust_puffs: list[dict[str, float]] = []
        self.notes: list[dict[str, float]] = []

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

    def update_geometry(self, geometry: PetGeometry, screen_w: int, screen_h: int) -> None:
        """Recalculate bounds/waypoints cleanly when scale or screen size changes."""
        # Keep the center-bottom anchor roughly stable across resizes
        old_anchor_x = self.x + self.geometry.origin_x
        old_anchor_y = self.y + self.geometry.win_h
        self.geometry = geometry
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.walk_waypoints = geometry.compute_waypoints(screen_w, screen_h)
        self.home = self.walk_waypoints[0]

        new_x = old_anchor_x - geometry.origin_x
        new_y = old_anchor_y - geometry.win_h
        self.x, self.y = geometry.clamp_to_screen(new_x, new_y, screen_w, screen_h)
        if self.one_shot_target is not None:
            self.one_shot_target = self.home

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
            self.direction = 1 if self.x < (self.screen_w / 2) else -1

    def start_walk(self) -> None:
        self.sound.play("start")
        self.auto_walking = True
        self.one_shot_target = None
        if self.state != STATE_WALK:
            self.leg_phase = 0.0
        self.walk_stop_phase = 0.0
        self.last_walk_sound_frame = self.frame
        self.state = STATE_WALK
        self.walk_waypoints = self.geometry.compute_waypoints(self.screen_w, self.screen_h)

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
        self.one_shot_target = None
        self._reset_idle_timer()
        self.walk_stop_phase = self.leg_phase if self.state == STATE_WALK else 0.0
        self.state = STATE_STAND
        self.impulse_squash(0.96, 1.04)
        self.set_mood(MOOD_NEUTRAL)

    def sit(self) -> None:
        self.sound.play("stop")
        self.auto_walking = False
        self.one_shot_target = None
        self._reset_idle_timer()
        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.state = STATE_SIT
        self.impulse_squash(1.08, 0.92)

    def sleep(self) -> None:
        self.sound.play("sleep")
        self.auto_walking = False
        self.one_shot_target = None
        self.last_idle_reaction_type = None
        self._reset_idle_timer()
        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.action = None
        self.action_ticks_left = 0
        self.food_type = None
        self.food_ticks_left = 0
        self.reaction = None
        self.reaction_ticks_left = 0
        self.reaction_text = None
        self.state = STATE_SLEEP
        self.impulse_squash(1.08, 0.93)
        self.set_mood(MOOD_SLEEPY)

    def wake_up(self) -> None:
        self.sound.play("wake")
        self.auto_walking = False
        self.one_shot_target = None
        self._reset_idle_timer()
        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.state = STATE_STAND
        self.impulse_squash(0.94, 1.07)
        self.set_mood(MOOD_NEUTRAL)

    def go_home(self) -> None:
        self.sound.play("home")
        self.auto_walking = False
        self.walk_waypoints = self.geometry.compute_waypoints(self.screen_w, self.screen_h)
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
            self.x, self.y, self.screen_w, self.screen_h
        )
        self.walk_stop_phase = self.leg_phase
        self.state = STATE_STAND
        self.impulse_squash(1.10, 0.90)
        self._reset_idle_timer(extra_min=60, extra_max=120)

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
        self.start_reaction("surprise", "Whoa!")
        self.spawn_sparkles(6)

    def handle_body_part_click(self, part: str) -> bool:
        """Apply click reaction for a body part name. Returns True if handled."""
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
    # Actions, feeding, reactions, reminders
    # ------------------------------------------------------------------
    def start_feeding(self, food_type: str) -> bool:
        if self.state == STATE_SLEEP or food_type not in FOOD_TYPES:
            return False
        self.food_type = food_type
        self.food_ticks_left = FOOD_VISIBLE_TICKS
        self.action = "eat"
        self.action_ticks_left = FEED_TICKS
        self.reaction = None
        self.reaction_ticks_left = 0
        self.reaction_text = None
        self.state_before_action = None
        self.auto_walking = False
        self.one_shot_target = None
        self._reset_idle_timer()
        self.sound.play("click")
        return True

    def trigger_action(self, name: str, ticks: int = GESTURE_TICKS) -> bool:
        if self.state == STATE_SLEEP:
            return False
        if self.action is None:
            self.state_before_action = self.state
        self.action = name
        self.action_ticks_left = ticks
        self._reset_idle_timer()
        if name in ("spray", "trumpet", "wave", "flap", "reminder"):
            self.sound.play(name)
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

    def start_water_reminder(self, notify: bool = True) -> None:
        if self.state == STATE_SLEEP:
            self.wake_up()
        self.reminders.trigger(notify=notify)
        self.sound.play("reminder")
        self.impulse_squash(0.95, 1.06)

    def confirm_drank_water(self) -> tuple[int, int, bool]:
        count, goal, hit_goal = self.reminders.confirm_drank()
        self.set_mood(MOOD_EXCITED if hit_goal else MOOD_HAPPY, 360)
        self.impulse_squash(0.90, 1.13)
        msg = f"Goal hit! {count}/{goal}!" if hit_goal else f"Yay! {count}/{goal} cups"
        self.start_reaction("happy", msg)
        self.spawn_sparkles(10 if hit_goal else 6)
        self.sound.play("trumpet" if hit_goal else "click")
        return (count, goal, hit_goal)

    def snooze_water_reminder(self) -> int:
        minutes = self.reminders.snooze()
        self.start_reaction("head_tickled", f"Later ({minutes}m)")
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

    def _spawn_dust_puff(self) -> None:
        self.dust_puffs.append(
            {
                "x": self._rng.uniform(-26.0, -14.0),
                "y": 46.0 + self._rng.uniform(-1.5, 1.5),
                "vx": self._rng.uniform(-0.55, -0.2),
                "vy": self._rng.uniform(-0.25, -0.05),
                "r": self._rng.uniform(2.0, 3.5),
                "life": 18.0,
            }
        )

    def _spawn_note(self) -> None:
        self.notes.append(
            {
                "x": 38.0 + self._rng.uniform(-3.0, 4.0),
                "y": -44.0 + self._rng.uniform(-3.0, 3.0),
                "vx": self._rng.uniform(0.15, 0.45),
                "vy": self._rng.uniform(-0.8, -0.45),
                "glyph": self._rng.choice(("\u266A", "\u266B")),
                "life": 36.0,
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
        """Advance simulation by one frame. Returns True if position moved."""
        self.frame += 1
        moved = False

        # Smooth elastic return of squash/stretch to (1.0, 1.0)
        self.scale_x += (1.0 - self.scale_x) * 0.22
        self.scale_y += (1.0 - self.scale_y) * 0.22

        # Water reminder scheduler & prompt countdown
        busy = self.action is not None or self.reaction is not None or self.dragging
        if self.reminders.should_trigger(busy=busy, sleeping=(self.state == STATE_SLEEP)):
            self.reminders.trigger(notify=True)
            self.sound.play("reminder")
            self.impulse_squash(0.95, 1.06)
        self.reminders.tick_prompt(sleeping=(self.state == STATE_SLEEP))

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

        # Reaction countdown
        if self.reaction_ticks_left > 0:
            self.reaction_ticks_left -= 1
            if self.reaction_ticks_left <= 0:
                self.reaction_ticks_left = 0
                self.reaction = None
                self.reaction_text = None
                self.idle_reaction_ticks = 0
                self.idle_reaction_type = None

        # Active gesture / feeding countdown
        if self.action is not None:
            self.action_ticks_left -= 1

            if self.action == "eat" and self.food_ticks_left > 0:
                self.food_ticks_left -= 1
                if self.food_ticks_left <= 0:
                    self.food_ticks_left = 0
                    self.food_type = None
                    self.set_mood(MOOD_HAPPY, 300)
                    self.impulse_squash(0.93, 1.09)
                    self.start_reaction("happy", "Yummy!")
                    self.spawn_sparkles(4)

            if self.action == "spray" and self.frame % 2 == 0:
                self.droplets.append(
                    {
                        "x": 42.0 + self._rng.uniform(-2.0, 2.0),
                        "y": -34.0 + self._rng.uniform(-2.0, 2.0),
                        "vx": self._rng.uniform(1.8, 3.8),
                        "vy": self._rng.uniform(-2.0, 0.7),
                        "life": 35.0,
                        "r": self._rng.uniform(1.8, 2.8),
                    }
                )

            if self.action == "trumpet" and self.frame % 14 == 0:
                self._spawn_note()

            if self.action_ticks_left <= 0:
                self.action = None
                if self.state_before_action is not None and not self.dragging:
                    prev = self.state_before_action
                    if prev == STATE_WALK:
                        self.state = STATE_STAND
                        self.auto_walking = False
                        self.one_shot_target = None
                        self.walk_stop_phase = 0.0
                        self.leg_phase = 0.0
                    else:
                        self.state = prev
                    if prev == STATE_SLEEP:
                        self.sound.play("wake")
                self.state_before_action = None
                self._reset_idle_timer()

        # Blinking
        if self.reaction is not None or self.state == STATE_SLEEP:
            self.blink = False
            self.blink_ticks = 0
        elif self.blink_ticks > 0:
            self.blink_ticks -= 1
            if self.blink_ticks <= 0:
                self.blink = False
                self.next_blink_ticks = self._next_blink_interval()
        else:
            self.next_blink_ticks -= 1
            if self.next_blink_ticks <= 0:
                self.blink = True
                self.blink_ticks = BLINK_DURATION_TICKS

        # Walk-stop settling animation
        if self.state == STATE_STAND and self.walk_stop_phase != 0.0:
            target_phase = round(self.walk_stop_phase / math.pi) * math.pi
            delta = target_phase - self.walk_stop_phase
            self.walk_stop_phase += delta * 0.22
            if abs(delta) < 0.025:
                self.walk_stop_phase = 0.0
                self.leg_phase = 0.0

        # Patrol / Go Home walking
        if self.state == STATE_WALK and not self.dragging:
            speed = self.config.walk_speed
            self.leg_phase += WALK_LEG_SWING * max(0.5, min(2.0, speed / 0.65))
            target: Optional[tuple[float, float]] = None
            if self.one_shot_target is not None:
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
                    if self.one_shot_target is not None:
                        self.one_shot_target = None
                        self.walk_stop_phase = self.leg_phase
                        self.state = STATE_STAND
                        self.direction = -1
                        self.impulse_squash(1.06, 0.94)
                    elif self.auto_walking:
                        self.walk_index = (self.walk_index + 1) % len(self.walk_waypoints)
                        nxt = self.walk_waypoints[self.walk_index]
                        self._face_toward(nxt[0] - self.x, nxt[1] - self.y)
                else:
                    self.x += speed * dx / dist
                    self.y += speed * dy / dist
                    moved = True
                    self._face_toward(dx, dy)
                    if self.frame - self.last_walk_sound_frame >= WALK_SOUND_INTERVAL_FRAMES:
                        self.sound.play("walk")
                        self.last_walk_sound_frame = self.frame
                        self._spawn_dust_puff()

        # Update particles
        self._step_particles()
        return moved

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
            {**n, "x": n["x"] + n["vx"] + math.sin(self.frame * 0.2) * 0.15, "y": n["y"] + n["vy"], "life": n["life"] - 1}
            for n in self.notes
            if n["life"] - 1 > 0
        ]
