#!/usr/bin/env python3
"""
Desktop Pet for Ubuntu - Shaded Baby Elephant + Water Reminder
------------------------------------------------------------------
Back on the Cairo 2D renderer (the one that has run reliably through
every earlier version on this machine), after the real-3D OpenGL
attempt failed to render/interact correctly. To still give it visual
depth, every shape is filled with a radial gradient (light near one
edge, dark near the other) instead of flat color, plus a soft drop
shadow underneath - a "sculpted" look without needing a GPU pipeline
that turned out to be too fragile in this setup.

Gestures still genuinely move the trunk/ears (these are vector shapes
with real control points, not a static image), they just aren't true
rotatable 3D geometry.

Requirements (Ubuntu):
    sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 libnotify-bin python3-cairo python3-pynput

Run:
    python3 desktop_pet.py
"""

import math
import random
import subprocess
import time
import signal
import os
import gi
import datetime

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib
import cairo

try:
    from pynput import keyboard as pynput_keyboard
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False

AUTO_HIDE_ON_PRINTSCREEN = True
AUTO_HIDE_MS = 400
MANUAL_HIDE_SAFETY_MS = 12000

DRAW_SCALE = 2.0
PET_W = int(110 * DRAW_SCALE)
PET_H = int(95 * DRAW_SCALE)
BUBBLE_H = 20
WIN_W = int(130 * DRAW_SCALE)
WIN_H = PET_H + BUBBLE_H

WALK_SPEED = 0.65
TICK_MS = 40
EDGE_MARGIN = 0

REMINDER_INTERVAL_MIN = 30
REMINDER_DISPLAY_TICKS = 250
GESTURE_TICKS = 90

FEED_TICKS = 120
FOOD_VISIBLE_TICKS = 85
REACTION_TICKS = 45
HEART_TICKS = 50
SURPRISE_TICKS = 30
TRUNK_REACTION_TICKS = 32
EAR_REACTION_TICKS = 32
BLINK_MIN_TICKS = 75
BLINK_MAX_TICKS = 180
BLINK_DURATION_TICKS = 5
HEAD_REACTION_TICKS = 30
BODY_REACTION_TICKS = 30
TAIL_REACTION_TICKS = 38
FOOT_REACTION_TICKS = 38
# ---------------------------------------------------------------
# Animation tuning
# ---------------------------------------------------------------
WALK_LEG_SWING = 0.14
WALK_BODY_BOB = 0.55	
WALK_HEAD_BOB = 0.35

SIT_BODY_DROP = 4.0
SIT_HEAD_DROP = 3.0

SLEEP_BREATH_SPEED = 0.15
SLEEP_BREATH_AMOUNT = 1.3

TAIL_IDLE_SWING = 2.5
TAIL_WALK_SWING = 5.0

EAR_IDLE_FLAP = 3.0
EAR_WALK_FLAP = 5.0

TRUNK_IDLE_SWING = 1.5
TRUNK_WALK_SWING = 3.0

BLINK_EASE_SPEED = 0.35

HAPPY_BOUNCE_AMOUNT = 2.2
SURPRISE_BOUNCE_AMOUNT = 5.5

REACTION_SHAKE_AMOUNT = 2.0

FOOD_BOUNCE_AMOUNT = 3.0
IDLE_REACTION_MIN_TICKS = 24
IDLE_REACTION_MAX_TICKS = 45

IDLE_INTERVAL_MIN_TICKS = 450
IDLE_INTERVAL_MAX_TICKS = 900

INTERACTION_MEMORY_TICKS = 300
INTERACTION_COOLDOWN_TICKS = 180


REMINDER_RESPONSE_DELAY_TICKS = 250
REMINDER_SNOOZE_MIN = 2

# ---------------------------------------------------------------
# Sound settings
# ---------------------------------------------------------------
SOUND_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "sounds"
)

SOUNDS_ENABLED = True

SOUND_FILES = {
    "walk": "walk.wav",
    "spray": "spray.wav",
    "trumpet": "trumpet.wav",
    "wave": "wave.wav",
    "flap": "flap.wav",
    "sleep": "sleep.wav",
    "wake": "wake.wav",
    "reminder": "reminder.wav",
    "click": "click.wav",
    "home": "home.wav",
    "start": "start.wav",
    "stop": "stop.wav",
}

STATE_WALK = "walk"
STATE_STAND = "stand"
STATE_SIT = "sit"
STATE_SLEEP = "sleep"
MOOD_HAPPY = "happy"
MOOD_NEUTRAL = "neutral"
MOOD_SLEEPY = "sleepy"
MOOD_EXCITED = "excited"
TIME_MORNING = "morning"
TIME_DAY = "day"
TIME_EVENING = "evening"
TIME_NIGHT = "night"
INTERACTION_NONE = "none"
INTERACTION_HEAD = "head"
INTERACTION_EAR = "ear"
INTERACTION_TRUNK = "trunk"
INTERACTION_BODY = "body"
INTERACTION_FOOT = "foot"
INTERACTION_TAIL = "tail"

SKIN = (0.58, 0.60, 0.63)
SKIN_LIGHT = (0.82, 0.84, 0.86)
SKIN_DARK = (0.34, 0.36, 0.39)
EAR_DARK = (0.40, 0.42, 0.45)
EAR_LIGHT = (0.66, 0.68, 0.70)
BLUSH = (0.92, 0.55, 0.55)

GESTURE_ICONS = {
    "wave": "\U0001F44B",
    "flap": "\U0001F442",
    "spray": "\U0001F4A6",
    "trumpet": "\U0001F4E3",
    "eat": "\U0001F34E",    
}


def shaded_fill(cr, cx, cy, rx, ry, light, base, dark, light_offset=(-0.35, -0.4)):
    """Set the source to a radial gradient so a filled shape reads as
    a rounded, lit 3D form instead of a flat cartoon blob."""
    lx = cx + light_offset[0] * rx
    ly = cy + light_offset[1] * ry
    grad = cairo.RadialGradient(lx, ly, 0, cx, cy, max(rx, ry) * 1.4)
    grad.add_color_stop_rgb(0, *light)
    grad.add_color_stop_rgb(0.55, *base)
    grad.add_color_stop_rgb(1, *dark)
    cr.set_source(grad)


def draw_shaded_ellipse(cr, cx, cy, rx, ry, light, base, dark):
    shaded_fill(cr, cx, cy, rx, ry, light, base, dark)
    cr.save()
    cr.translate(cx, cy)
    cr.scale(rx, ry)
    cr.arc(0, 0, 1, 0, 2 * math.pi)
    cr.restore()
    cr.fill()


def draw_taper(cr, p0, p1, p2, light, base, dark, segments=14, base_r=6.5, tip_r=2.0):
    for i in range(segments + 1):
        t = i / segments
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        r = base_r + (tip_r - base_r) * t
        draw_shaded_ellipse(cr, x, y, r, r, light, base, dark)
    return p2


class DesktopPet(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)

        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(True)
        self.set_default_size(WIN_W, WIN_H)
        self.set_app_paintable(True)
        self.set_resizable(False)
        self.ear_reaction_side = None
        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.last_idle_reaction_type = None
        self.last_interaction = INTERACTION_NONE
        self.last_interaction_ticks = 0
        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )
        self.mood = MOOD_NEUTRAL
        self.mood_ticks = 0
        self.idle_time_ticks = 0
        self.time_period = self.get_time_period()
        self.time_check_ticks = 0
        self.interaction_cooldown_ticks = 0

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual and screen.is_composited():
            self.set_visual(visual)
        else:
            print("Warning: no compositor detected, background may not be transparent.")

        self.connect("draw", self.on_draw)
        self.connect("destroy", Gtk.main_quit)
        self.connect("button-press-event", self.on_button_press)
        self.connect("button-release-event", self.on_button_release)
        self.connect("motion-notify-event", self.on_motion)
        self.connect("map-event", self.on_map)

        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )

        monitor = screen.get_display().get_primary_monitor() or screen.get_display().get_monitor(0)
        geo = monitor.get_geometry()
        self.screen_w = geo.width
        self.screen_h = geo.height

        self.direction = -1
        self.state = STATE_STAND

        self.blink = False
        self.blink_ticks = 0
        self.next_blink_ticks = random.randint(
            BLINK_MIN_TICKS,
            BLINK_MAX_TICKS
        )

        self.frame = 0
        self.leg_phase = 0.0
        self.walk_stop_phase = 0.0
        self.state = STATE_STAND
        self.last_walk_sound_frame = 0
        self.dragging = False
        self.drag_offset = (0, 0)


        self.mouse_down_x = 0
        self.mouse_down_y = 0
        self.mouse_moved = False
        self.mouse_pressed = False
        self.auto_walking = False
        self.one_shot_target = None
        self.walk_waypoints = []
        self.walk_index = 0

        self.action = None
        self.action_ticks_left = 0
        self.state_before_action = None

        self.last_reminder_slot = None
        self.reminder_text = "Time to drink water!"
        self.reminder_pending = False
        self.reminder_question_ticks = 0
        self.reminder_snooze_until = 0

        self.droplets = []
        # Feeding state
        self.food_type = None
        self.food_ticks_left = 0        

        # Reaction state
        self.reaction = None
        self.reaction_ticks_left = 0
        self.reaction_text = None

        # Floating hearts
        self.hearts = []
        wps = self.compute_waypoints()

        # Home is always the RIGHT-BOTTOM corner.
        self.home = wps[0]
        self.x = self.home[0]
        self.y = self.home[1]

        self.move(int(self.x), int(self.y))

        self._build_menu()
        self._start_hotkey_listener()

        GLib.timeout_add(TICK_MS, self.tick)

    def set_mood(self, mood, ticks=0):
        if mood not in (
            MOOD_HAPPY,
            MOOD_NEUTRAL,
            MOOD_SLEEPY,
            MOOD_EXCITED
        ):
            return

        self.mood = mood
        self.mood_ticks = ticks

    def remember_interaction(self, interaction):

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.ear_reaction_side = None

        self.last_interaction = interaction
        self.last_interaction_ticks = (
            INTERACTION_MEMORY_TICKS
        )

        self.interaction_cooldown_ticks = (
            INTERACTION_COOLDOWN_TICKS
        )
        self.idle_time_ticks = 0
        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )
        if interaction in (
            INTERACTION_HEAD,
            INTERACTION_EAR,
            INTERACTION_BODY,
        ):
            self.set_mood(
                MOOD_HAPPY,
                240
            )

        elif interaction in (
            INTERACTION_TRUNK,
            INTERACTION_FOOT,
            INTERACTION_TAIL,
        ):
            self.set_mood(
                MOOD_EXCITED,
                180
            )

    def get_time_period(self):
        hour = datetime.datetime.now().hour

        if 5 <= hour < 10:
            return TIME_MORNING

        if 10 <= hour < 17:
            return TIME_DAY

        if 17 <= hour < 21:
            return TIME_EVENING

        return TIME_NIGHT

    # ---------------------------------------------------------------
    # Sound effects
    # ---------------------------------------------------------------
    def play_sound(self, name):
        if not SOUNDS_ENABLED:
            return

        filename = SOUND_FILES.get(name)

        if not filename:
            return

        path = os.path.join(SOUND_DIR, filename)

        if not os.path.isfile(path):
            return

        try:
            subprocess.Popen(
                ["paplay", path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        except Exception:
            pass

    # ---------------------------------------------------------------
    # Hiding for screenshots
    # ---------------------------------------------------------------
    def manual_hide(self, safety_ms):
        if not self.get_visible():
            return
        self.hide()
        GLib.timeout_add(safety_ms, self._reveal)

    def toggle_hidden(self):
        if self.get_visible():
            self.hide()
        else:
            self.show_all()
        return False

    def _auto_hide_for_screenshot(self):
        if not self.get_visible():
            return False
        self.hide()
        GLib.timeout_add(AUTO_HIDE_MS, self._reveal)
        return False

    def _reveal(self):
        if not self.get_visible():
            self.show_all()
        return False

    def _start_hotkey_listener(self):
        # Prevent multiple pynput listeners.
        if getattr(self, "_kb_listener", None) is not None:
            try:
                if self._kb_listener.is_alive():
                    return
            except Exception:
                pass

        if not PYNPUT_AVAILABLE:
            print(
                "pynput not installed - the F9 hide/show hotkey and "
                "auto-hide-on-PrintScreen are disabled. Install with: "
                "sudo apt install python3-pynput"
            )
            return

        def on_press(key):
            try:
                if key == pynput_keyboard.Key.f9:
                    GLib.idle_add(self.toggle_hidden)

                elif (
                    AUTO_HIDE_ON_PRINTSCREEN
                    and key == pynput_keyboard.Key.print_screen
                ):
                    GLib.idle_add(self._auto_hide_for_screenshot)

            except Exception:
                pass

        try:
            self._kb_listener = pynput_keyboard.Listener(
                on_press=on_press
            )

            self._kb_listener.daemon = True
            self._kb_listener.start()

        except Exception as e:
            self._kb_listener = None
            print("Could not start keyboard listener:", e)

    # ---------------------------------------------------------------
    # Click-through
    # ---------------------------------------------------------------
    def on_map(self, widget, event):
        self.update_input_shape()
        return False

    def update_input_shape(self):
        win = self.get_window()
        if win is None:
            return

        try:
            region = cairo.Region()

            def add_rect(x, y, width, height):
                rect = cairo.Region(
                    cairo.RectangleInt(x, y, width, height)
                )
                region.union(rect)

            # -------------------------------------------------------
            # Elephant input areas
            # -------------------------------------------------------

            # Main body
            add_rect(65, 85, 130, 55)

            # Head
            add_rect(120, 45, 95, 75)

            # Ear
            add_rect(85, 50, 75, 75)

            # Trunk
            add_rect(170, 65, 55, 95)

            # Feet
            add_rect(65, 135, 160, 45)

            # Tail
            add_rect(35, 95, 45, 65)

            win.input_shape_combine_region(region, 0, 0)

        except Exception as e:
            print("Could not set input shape:", e)

            # ---------------------------------------------------------------
    def compute_waypoints(self, margin=EDGE_MARGIN):

        # These values represent the visible elephant inside
        # the transparent GTK window.
        elephant_left = 55
        elephant_right = 215
        elephant_top = 55
        elephant_bottom = 205

        # Put the visible elephant against the screen edges.
        left_x = margin - elephant_left
        right_x = self.screen_w - elephant_right - margin

        top_y = margin - elephant_top
        bottom_y = self.screen_h - elephant_bottom - margin

        # Route:
        #
        # 1. RIGHT-BOTTOM  = HOME
        # 2. LEFT-BOTTOM
        # 3. LEFT-TOP
        # 4. RIGHT-TOP
        #
        return [
            (right_x, bottom_y),
            (left_x, bottom_y),
            (left_x, top_y),
            (right_x, top_y),
        ]
    # ---------------------------------------------------------------
    def _build_menu(self):
        self.menu = Gtk.Menu()

        for label, handler in (
            ("Walk", lambda w: self.start_walk()),
            ("Stand", lambda w: self.stand()),
            ("Sit", lambda w: self.stop_walk()),
            ("Sleep", lambda w: self.force_sleep()),
            ("Wake Up", lambda w: self.wake_up()),
            ("Go Home", lambda w: self.go_home()),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", handler)
            self.menu.append(item)

        self.menu.append(Gtk.SeparatorMenuItem())

        for label, food in (
            ("Feed Apple", "apple"),
            ("Feed Banana", "banana"),
            ("Feed Carrot", "carrot"),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect(
                "activate",
                lambda w, f=food: self.start_feeding(f)
            )
            self.menu.append(item)

        self.menu.append(Gtk.SeparatorMenuItem())

        for label, name in (
            ("Wave Trunk", "wave"),
            ("Flap Ears", "flap"),
            ("Spray Water", "spray"),
            ("Trumpet!", "trumpet"),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect(
                "activate",
                lambda w, n=name: self.trigger_action(
                    n,
                    GESTURE_TICKS
                )
            )
            self.menu.append(item)

        self.menu.append(Gtk.SeparatorMenuItem())

        remind_item = Gtk.MenuItem(label="Remind me now")
        remind_item.connect(
            "activate",
            lambda w: self.start_water_reminder()
        )
        self.menu.append(remind_item)

        self.menu.append(Gtk.SeparatorMenuItem())

        hide_item = Gtk.MenuItem(label="Hide (for screenshot)")
        hide_item.connect("activate", lambda w: self.manual_hide(MANUAL_HIDE_SAFETY_MS))
        self.menu.append(hide_item)

        self.menu.append(Gtk.SeparatorMenuItem())

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", lambda w: Gtk.main_quit())
        self.menu.append(quit_item)

        self.menu.show_all()

    # ---------------------------------------------------------------
    def start_walk(self):
        self.play_sound("start")

        self.auto_walking = True
        self.one_shot_target = None

        if self.state != STATE_WALK:
            self.leg_phase = 0.0

        self.walk_stop_phase = 0.0
        self.last_walk_sound_frame = self.frame
        self.state = STATE_WALK
        self.walk_waypoints = self.compute_waypoints()

        # If currently at Home, the next destination
        # is the LEFT-BOTTOM corner.
        if (
            abs(self.x - self.home[0]) <= 5
            and abs(self.y - self.home[1]) <= 5
        ):
            self.walk_index = 1

            # Home -> LEFT
            self.direction = -1

            return

        # Otherwise find the nearest waypoint.
        cur_x = self.x
        cur_y = self.y

        nearest = min(
            range(len(self.walk_waypoints)),
            key=lambda i:
                (
                    self.walk_waypoints[i][0] - cur_x
                ) ** 2
                +
                (
                    self.walk_waypoints[i][1] - cur_y
                ) ** 2
        )

        # Move toward the nearest waypoint first.
        # This prevents the elephant from walking in place
        # while waiting to reach a distant next waypoint.
        self.walk_index = nearest

        next_target = self.walk_waypoints[
            self.walk_index
        ]

        # If we are already at the nearest waypoint,
        # immediately continue to the next waypoint.
        if (
            abs(next_target[0] - self.x) <= 5
            and abs(next_target[1] - self.y) <= 5
        ):
            self.walk_index = (
                nearest + 1
            ) % len(self.walk_waypoints)

            next_target = self.walk_waypoints[
                self.walk_index
            ]

        dx = next_target[0] - self.x
        dy = next_target[1] - self.y

        if abs(dx) > 1:
            self.direction = (
                1
                if dx > 0
                else -1
            )

        elif abs(dy) > 1:
            # Left side -> face RIGHT.
            if self.x < (self.screen_w / 2):
                self.direction = 1

            # Right side -> face LEFT.
            else:
                self.direction = -1

    def stop_walk(self):
        self.play_sound("stop")

        self.auto_walking = False
        self.one_shot_target = None

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.ear_reaction_side = None
        self.idle_time_ticks = 0
        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )

        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.state = STATE_SIT
        
    def stand(self):
        self.auto_walking = False
        self.one_shot_target = None

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.ear_reaction_side = None
        self.idle_time_ticks = 0
        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )

        self.walk_stop_phase = self.leg_phase
        self.state = STATE_STAND
        self.set_mood(MOOD_NEUTRAL)

    def force_sleep(self):
        self.play_sound("sleep")

        self.auto_walking = False
        self.one_shot_target = None

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.last_idle_reaction_type = None        
        self.ear_reaction_side = None
        self.idle_time_ticks = 0
        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )

        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.state = STATE_SLEEP
        self.set_mood(MOOD_SLEEPY)

    def wake_up(self):
        self.play_sound("wake")

        self.auto_walking = False
        self.one_shot_target = None

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.ear_reaction_side = None
        self.idle_time_ticks = 0

        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )

        self.walk_stop_phase = 0.0
        self.leg_phase = 0.0
        self.state = STATE_STAND
        self.set_mood(MOOD_NEUTRAL)
    
    def go_home(self):
        self.play_sound("home")

        self.auto_walking = False

        self.walk_waypoints = self.compute_waypoints()

        self.one_shot_target = self.walk_waypoints[0]

        # Home is RIGHT-BOTTOM.
        self.leg_phase = 0.0
        self.walk_stop_phase = 0.0
        self.last_walk_sound_frame = self.frame
        self.state = STATE_WALK

        dx = self.one_shot_target[0] - self.x

        if abs(dx) > 1:
            self.direction = (
                1 if dx > 0 else -1
            )
        else:
            # Already horizontally at Home.
            self.direction = -1

    # ---------------------------------------------------------------
    def on_button_press(self, widget, event):
        # -----------------------------------------------------------
        # Double-click = Surprise reaction
        # -----------------------------------------------------------
        if event.button == 1 and event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:

            if not self.dragging:
                self.action = None
                self.action_ticks_left = 0
                self.food_type = None
                self.food_ticks_left = 0
                self.set_mood(MOOD_EXCITED, 180)

                self.start_reaction(
                    "surprise",
                    "Whoa!"
                )

                return True
        if event.button == 1:

            self.play_sound("click")

            # Left mouse button is now actually pressed.
            self.mouse_pressed = True

            self.mouse_down_x = event.x
            self.mouse_down_y = event.y
            self.mouse_moved = False

            self.dragging = False

            self.drag_offset = (
                event.x,
                event.y
            )

            return True

        elif event.button == 3:

            self.menu.popup_at_pointer(event)
            return True

        return True

    def on_button_release(self, widget, event):

        if event.button == 1:

            was_dragging = self.dragging

            # Mouse button is no longer pressed.
            self.mouse_pressed = False

            self.dragging = False

            if was_dragging:
                self.walk_stop_phase = self.leg_phase
                self.state = STATE_STAND
                self.idle_reaction_ticks = 0
                self.idle_reaction_type = None
                self.ear_reaction_side = None
                self.idle_time_ticks = 0

                self.next_idle_reaction = random.randint(
                    IDLE_INTERVAL_MIN_TICKS + 60,
                    IDLE_INTERVAL_MAX_TICKS + 120
                )

            else:

                # It was a click, not a drag.
                self.handle_elephant_click(
                    self.mouse_down_x,
                    self.mouse_down_y
                )

        return True

    def handle_elephant_click(self, x, y):
        # Do not replace an active reaction with another click reaction.
        if self.reaction is not None:
            return

        # -----------------------------------------------------------
        # Convert mouse coordinates to the elephant's local
        # unscaled / unmirrored drawing coordinates.
        # -----------------------------------------------------------

        base_x = 65 * DRAW_SCALE
        base_y = 95

        if self.direction < 0:
            local_x = (base_x - x) / DRAW_SCALE
        else:
            local_x = (x - base_x) / DRAW_SCALE

        local_y = (
            (y - base_y) / DRAW_SCALE
        )

        # -----------------------------------------------------------
        # TAIL
        # -----------------------------------------------------------
        #
        # Actual tail is approximately:
        #   x = -40 to -32
        #   y = 13 to 38
        #
        # Check this BEFORE body and feet.
        # -----------------------------------------------------------

        if (
            -46 <= local_x <= -27
            and 8 <= local_y <= 42
        ):
            self.start_reaction(
                "tail_tickled",
                "Hey!"
            )
            self.remember_interaction(
                INTERACTION_TAIL
            )            
            return


        # -----------------------------------------------------------
        # FOOT
        # -----------------------------------------------------------
        # Tight hitbox around the actual feet.
        # -----------------------------------------------------------

        if (
            -26 <= local_x <= -14
            and 36 <= local_y <= 48
        ) or (
            -14 <= local_x <= -3
            and 37 <= local_y <= 49
        ) or (
            -3 <= local_x <= 15
            and 37 <= local_y <= 49
        ) or (
            15 <= local_x <= 27
            and 36 <= local_y <= 48
        ):
            self.start_reaction(
                "foot_tapped",
                "Hey!"
            )
            self.remember_interaction(
                INTERACTION_FOOT
            )            
            return

        # -----------------------------------------------------------
        # TRUNK
        # -----------------------------------------------------------

        if (
            20 <= local_x <= 50
            and -8 <= local_y <= 48
        ):
            self.action = None
            self.action_ticks_left = 0

            self.food_type = None
            self.food_ticks_left = 0

            self.start_reaction(
                "trunk_tickled",
                "That tickles!"
            )
            self.remember_interaction(
                INTERACTION_TRUNK
            )            
            return

        # -----------------------------------------------------------
        # EAR
        # -----------------------------------------------------------

        if (
            -28 <= local_x <= 8
            and -40 <= local_y <= 30
        ):
            self.action = None
            self.action_ticks_left = 0

            self.food_type = None
            self.food_ticks_left = 0

            self.ear_reaction_side = "ear"

            self.start_reaction(
                "ear_tickled",
                "Hey!"
            )
            self.remember_interaction(
                INTERACTION_EAR
            )            
            return

        # -----------------------------------------------------------
        # HEAD
        # -----------------------------------------------------------

        if (
            0 <= local_x <= 38
            and -38 <= local_y <= 25
        ):
            self.start_reaction(
                "head_tickled",
                None
            )
            self.remember_interaction(
                INTERACTION_HEAD
            )            
            return

        # -----------------------------------------------------------
        # BODY
        # -----------------------------------------------------------

        if (
            -40 <= local_x <= 32
            and 0 <= local_y <= 48
        ):
            self.start_reaction(
                "body_tickled",
                None
            )
            self.remember_interaction(
                INTERACTION_BODY
            )            
            return

    def on_motion(self, widget, event):

        # -----------------------------------------------------------
        # IMPORTANT:
        # Hovering over the elephant must NOT start dragging.
        # Only process motion while left mouse button is pressed.
        # -----------------------------------------------------------

        if not self.mouse_pressed:
            return True

        # -----------------------------------------------------------
        # Detect actual drag
        # -----------------------------------------------------------

        if not self.dragging:

            dx = event.x - self.mouse_down_x
            dy = event.y - self.mouse_down_y

            distance = math.hypot(dx, dy)

            # Small movement after clicking is still a click.
            if distance < 5:
                return True

            # Mouse moved enough while button is held.
            self.mouse_moved = True
            self.dragging = True

            self.auto_walking = False
            self.one_shot_target = None

            if self.state == STATE_WALK:
                self.walk_stop_phase = self.leg_phase

            self.state = STATE_STAND
            self.idle_reaction_ticks = 0
            self.idle_reaction_type = None
            self.ear_reaction_side = None
            self.idle_time_ticks = 0

            self.next_idle_reaction = random.randint(
                IDLE_INTERVAL_MIN_TICKS,
                IDLE_INTERVAL_MAX_TICKS
            )

        # -----------------------------------------------------------
        # Move elephant while actually dragging
        # -----------------------------------------------------------

        if self.dragging:

            ptr = (
                self.get_display()
                .get_default_seat()
                .get_pointer()
            )

            _, px, py = ptr.get_position()

            self.x = px - self.drag_offset[0]
            self.y = py - self.drag_offset[1]

            self.move(
                int(self.x),
                int(self.y)
            )

        return True

    # ---------------------------------------------------------------
    
    def start_water_reminder(self):
        self.reminder_snooze_until = 0

        self.reminder_pending = True
        self.reminder_question_ticks = (
            REMINDER_RESPONSE_DELAY_TICKS
        )

        self.trigger_action(
            "reminder",
            REMINDER_DISPLAY_TICKS
        )    
    
    
    def check_water_reminder(self):
        now = time.localtime()

        # -----------------------------------------------------------
        # 5-minute repeat after "No"
        # -----------------------------------------------------------
        if (
            self.reminder_snooze_until > 0
            and time.time() >= self.reminder_snooze_until
        ):
            self.reminder_snooze_until = 0

            self.reminder_pending = True
            self.reminder_question_ticks = (
                REMINDER_RESPONSE_DELAY_TICKS
            )

            self.trigger_action(
                "reminder",
                REMINDER_DISPLAY_TICKS
            )

            return

        # Do not interrupt another animation.
        if (
            self.action is not None
            or self.reaction is not None
            or self.dragging
        ):
            return

        # -----------------------------------------------------------
        # Normal 30-minute reminder
        # -----------------------------------------------------------
        current_slot = (
            now.tm_hour,
            now.tm_min
        )

        if (
            now.tm_min % REMINDER_INTERVAL_MIN == 0
            and current_slot != self.last_reminder_slot
            and not self.reminder_pending
            and self.reminder_snooze_until <= 0
        ):
            self.last_reminder_slot = current_slot

            self.reminder_pending = True
            self.reminder_question_ticks = (
                REMINDER_RESPONSE_DELAY_TICKS
            )

            self.trigger_action(
                "reminder",
                REMINDER_DISPLAY_TICKS
            )

    def ask_water_question(self):
        dialog = Gtk.MessageDialog(
            parent=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Did you drink water?"
        )

        dialog.format_secondary_text(
            "Your desktop elephant wants to know. 💧"
        )

        response = dialog.run()
        dialog.destroy()

        if response == Gtk.ResponseType.YES:
            self.reminder_pending = False
            self.reminder_question_ticks = 0
            self.reminder_snooze_until = 0

        elif response == Gtk.ResponseType.NO:
            self.reminder_pending = False
            self.reminder_question_ticks = 0

            self.reminder_snooze_until = (
                time.time()
                + (REMINDER_SNOOZE_MIN * 60)
            )

        else:
            self.reminder_pending = False
            self.reminder_question_ticks = 0

            self.reminder_snooze_until = (
                time.time()
                + (REMINDER_SNOOZE_MIN * 60)
            )


    def start_feeding(self, food_type):
        if self.state == STATE_SLEEP:
            return
        if food_type not in ("apple", "banana", "carrot"):
            return

        self.food_type = food_type
        self.food_ticks_left = FOOD_VISIBLE_TICKS

        self.action = "eat"
        self.action_ticks_left = FEED_TICKS
        self.reaction = None
        self.reaction_ticks_left = 0
        self.reaction_text = None
        self.hearts = []

        self.state_before_action = None

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.ear_reaction_side = None

        self.idle_time_ticks = 0
        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )

        self.auto_walking = False
        self.one_shot_target = None

        self.play_sound("click")

    def start_reaction(self, reaction, text=None):

        # -----------------------------------------------------------
        # User reactions take priority over menu actions.
        # -----------------------------------------------------------
        if reaction not in (
            "happy",
            "surprise"
        ):
            self.action = None
            self.action_ticks_left = 0
            self.food_type = None
            self.food_ticks_left = 0
            self.state_before_action = None

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.idle_time_ticks = 0

        self.reaction = reaction

        if reaction == "surprise":
            self.reaction_ticks_left = SURPRISE_TICKS

        elif reaction == "trunk_tickled":
            self.reaction_ticks_left = TRUNK_REACTION_TICKS

        elif reaction == "ear_tickled":
            self.reaction_ticks_left = EAR_REACTION_TICKS

        elif reaction == "head_tickled":
            self.reaction_ticks_left = HEAD_REACTION_TICKS

        elif reaction == "body_tickled":
            self.reaction_ticks_left = BODY_REACTION_TICKS

        elif reaction == "tail_tickled":
            self.reaction_ticks_left = TAIL_REACTION_TICKS

        elif reaction == "foot_tapped":
            self.reaction_ticks_left = FOOT_REACTION_TICKS

        else:
            self.reaction_ticks_left = REACTION_TICKS

        self.reaction_text = text

        if reaction == "happy":

            self.hearts = [
                [-12, -8, 50],
                [2, -14, 45],
                [15, -5, 55],
            ]

        elif reaction == "surprise":

            self.hearts = []
        elif reaction == "trunk_tickled":
            self.hearts = []

    # --------------------------------------------------------------- 

    def trigger_action(self, name, ticks):
        if self.state == STATE_SLEEP:
            return
        if self.action is None:
            self.state_before_action = self.state

        self.action = name
        self.action_ticks_left = ticks

        # -----------------------------------------------------------
        # Feeding
        # -----------------------------------------------------------

        self.idle_time_ticks = 0
        self.next_idle_reaction = random.randint(
            IDLE_INTERVAL_MIN_TICKS,
            IDLE_INTERVAL_MAX_TICKS
        )

        self.idle_reaction_ticks = 0
        self.idle_reaction_type = None
        self.ear_reaction_side = None

        # -----------------------------------------------------------
        # Sound
        # -----------------------------------------------------------
        if name in (
            "spray",
            "trumpet",
            "wave",
            "flap",
            "reminder"
        ):
            self.play_sound(name)

        if name == "eat":
            self.play_sound("click")

        if name == "reminder":
            try:
                subprocess.Popen(
                    [
                        "notify-send",
                        "-i",
                        "dialog-information",
                        "Water break!",
                        "Your desktop elephant says: drink some water \U0001F4A7"
                    ]
                )
            except FileNotFoundError:
                pass

    # ---------------------------------------------------------------
    # Autonomous idle reaction
    # ---------------------------------------------------------------
    def start_idle_reaction(self):
        self.idle_reaction_type = None
        self.ear_reaction_side = None

        self.idle_reaction_ticks = random.randint(
            IDLE_REACTION_MIN_TICKS,
            IDLE_REACTION_MAX_TICKS
        )

        # -----------------------------------------------------------
        # Choose behavior based on time and mood
        # -----------------------------------------------------------

        if self.time_period == TIME_MORNING:

            choices = [
                "ear",
                "ear",
                "trunk",
            ]

        elif self.time_period == TIME_EVENING:

            choices = [
                "ear",
                "trunk",
                "trunk",
            ]

        elif self.time_period == TIME_NIGHT:

            choices = [
                "trunk",
            ]

        elif self.mood == MOOD_HAPPY:

            choices = [
                "ear",
                "ear",
                "trunk",
            ]

        elif self.mood == MOOD_EXCITED:

            choices = [
                "ear",
                "trunk",
                "trunk",
            ]

        else:

            choices = [
                "ear",
                "trunk",
                "tail"
            ]

        # -----------------------------------------------------------
        # Personality variation
        # -----------------------------------------------------------

        personality_roll = random.random()

        if self.mood == MOOD_EXCITED:
            if (
                "trunk" in choices
                and personality_roll < 0.70
            ):
                choices = [
                    "trunk"
                ] * 3 + [
                    choice
                    for choice in choices
                    if choice != "trunk"
                ]

        elif self.mood == MOOD_HAPPY:
            if (
                "ear" in choices
                and personality_roll < 0.70
            ):
                choices = [
                    "ear"
                ] * 3 + [
                    choice
                    for choice in choices
                    if choice != "ear"
                ]

        if (
            self.last_idle_reaction_type in choices
            and len(choices) > 1
        ):
            alternate_choices = [
                choice
                for choice in choices
                if choice != self.last_idle_reaction_type
            ]

            self.idle_reaction_type = random.choice(
                alternate_choices
            )

        else:
            self.idle_reaction_type = random.choice(
                choices
            )
        if self.idle_reaction_type == "tail":
            self.ear_reaction_side = None

        self.last_idle_reaction_type = (
            self.idle_reaction_type
        )

        # -----------------------------------------------------------
        # React differently based on recent user interaction
        # -----------------------------------------------------------

        if (
            self.last_interaction != INTERACTION_NONE
            and self.last_interaction_ticks > 0
        ):

            if self.last_interaction == INTERACTION_EAR:
                preferred_choices = [
                    choice
                    for choice in choices
                    if choice != "ear"
                ]

                if preferred_choices:
                    self.idle_reaction_type = random.choice(
                        preferred_choices
                    )

            elif self.last_interaction == INTERACTION_TRUNK:
                preferred_choices = [
                    choice
                    for choice in choices
                    if choice != "trunk"
                ]

                if preferred_choices:
                    self.idle_reaction_type = random.choice(
                        preferred_choices
                    )

        # -----------------------------------------------------------
        # Fallback selection
        # -----------------------------------------------------------

        if self.idle_reaction_type is None:
            self.idle_reaction_type = random.choice(
                choices
            )

        self.last_idle_reaction_type = (
            self.idle_reaction_type
        )
        
    # ---------------------------------------------------------------
    # Animation helpers
    # ---------------------------------------------------------------

    def get_walk_phase(self):
        return math.sin(self.leg_phase)

    def get_walk_phase_opposite(self):
        return math.sin(self.leg_phase + math.pi)

    def get_breath_phase(self):
        return math.sin(self.frame * SLEEP_BREATH_SPEED)

    def get_idle_sway(self):
        return math.sin(self.frame * 0.035)

    def get_idle_ear_motion(self):
        return math.sin(self.frame * 0.08)

    def get_idle_tail_motion(self):
        return math.sin(self.frame * 0.06)

    def get_idle_trunk_motion(self):
        return math.sin(self.frame * 0.055)
        
    # ---------------------------------------------------------------
    def tick(self):
        self.frame += 1

        self.check_water_reminder()

        # -----------------------------------------------------------
        # Water reminder response delay
        # -----------------------------------------------------------
        if self.reminder_question_ticks > 0:
            self.reminder_question_ticks -= 1

            if self.reminder_question_ticks <= 0:
                self.reminder_question_ticks = 0

                if self.reminder_pending:
                    self.ask_water_question()
        # -----------------------------------------------------------
        # Update time period periodically
        # -----------------------------------------------------------

        self.time_check_ticks -= 1

        if self.time_check_ticks <= 0:

            self.time_check_ticks = 600

            new_period = self.get_time_period()

            if new_period != self.time_period:

                self.time_period = new_period

                if self.time_period == TIME_NIGHT:

                    self.set_mood(
                        MOOD_SLEEPY,
                        0
                    )

                elif self.time_period == TIME_MORNING:

                    self.set_mood(
                        MOOD_EXCITED,
                        0
                    )

                else:

                    self.set_mood(
                        MOOD_NEUTRAL,
                        0
                    )

        if self.mood_ticks > 0:
            self.mood_ticks -= 1

            if self.mood_ticks <= 0:
                self.mood_ticks = 0
                self.mood = MOOD_NEUTRAL

        if self.last_interaction_ticks > 0:
            self.last_interaction_ticks -= 1

            if self.last_interaction_ticks <= 0:
                self.last_interaction = INTERACTION_NONE
        if self.interaction_cooldown_ticks > 0:
            self.interaction_cooldown_ticks -= 1

            if self.interaction_cooldown_ticks < 0:
                self.interaction_cooldown_ticks = 0                

        # -----------------------------------------------------------
        # Track genuine idle time
        # -----------------------------------------------------------

        if (
            self.state == STATE_STAND
            and not self.dragging
            and self.action is None
            and self.food_type is None
            and self.reaction is None
            and self.idle_reaction_ticks <= 0
            and self.walk_stop_phase == 0.0
        ):
            self.idle_time_ticks += 1

        else:
            self.idle_time_ticks = 0

        # -----------------------------------------------------------
        # Random idle reaction
        # -----------------------------------------------------------
        if (
            self.state == STATE_STAND
            and not self.dragging
            and self.action is None
            and self.food_type is None
            and self.reaction is None
            and self.idle_reaction_ticks <= 0
            and self.interaction_cooldown_ticks <= 0
            and self.walk_stop_phase == 0.0
        ):

            self.next_idle_reaction -= 1

            if self.next_idle_reaction <= 0:
                self.start_idle_reaction()

                self.next_idle_reaction = random.randint(
                    IDLE_INTERVAL_MIN_TICKS,
                    IDLE_INTERVAL_MAX_TICKS
                )

        if self.idle_reaction_ticks > 0:
            self.idle_reaction_ticks -= 1

            if self.idle_reaction_ticks <= 0:
                self.idle_reaction_ticks = 0
                self.idle_reaction_type = None
                self.ear_reaction_side = None

                self.next_idle_reaction = random.randint(
                    IDLE_INTERVAL_MIN_TICKS,
                    IDLE_INTERVAL_MAX_TICKS
                )

        # -----------------------------------------------------------
        # Reaction timer
        # -----------------------------------------------------------
        if self.reaction_ticks_left > 0:

            self.reaction_ticks_left -= 1

            if self.reaction_ticks_left <= 0:

                self.reaction_ticks_left = 0
                self.reaction = None
                self.reaction_text = None
                self.ear_reaction_side = None
                self.idle_reaction_ticks = 0
                self.idle_reaction_type = None
                self.hearts = []

        # -----------------------------------------------------------
        # Actions: spray / trumpet / wave / flap / reminder
        # -----------------------------------------------------------
        if self.action is not None:
            self.action_ticks_left -= 1

            if self.action == "eat":

                self.food_ticks_left -= 1

                if self.food_ticks_left <= 0:

                    self.food_ticks_left = 0
                    self.food_type = None
                    self.set_mood(MOOD_HAPPY, 300)

                    self.start_reaction(
                        "happy",
                        "Yummy!"
                    )

            if self.action == "spray" and self.frame % 2 == 0:
                self.droplets.append({
                    "x": 42 + random.uniform(-2, 2),
                    "y": -34 + random.uniform(-2, 2),
                    "vx": random.uniform(1.8, 3.8),
                    "vy": random.uniform(-1.8, 0.8),
                    "life": 35,
                })

            if self.action_ticks_left <= 0:
                self.action = None

                if (
                    self.state_before_action is not None
                    and not self.dragging
                ):
                    previous_state = self.state_before_action

                    if previous_state == STATE_WALK:
                        self.state = STATE_STAND
                        self.auto_walking = False
                        self.one_shot_target = None
                        self.walk_stop_phase = 0.0
                        self.leg_phase = 0.0
                    else:
                        self.state = previous_state

                    if previous_state == STATE_SLEEP:
                        self.play_sound("wake")

                self.state_before_action = None
                self.idle_time_ticks = 0
                self.next_idle_reaction = random.randint(
                    IDLE_INTERVAL_MIN_TICKS,
                    IDLE_INTERVAL_MAX_TICKS
                )

        # -----------------------------------------------------------
        # Move water droplets
        # -----------------------------------------------------------
        new_drops = []

        for d in self.droplets:
            d["x"] += d["vx"]
            d["y"] += d["vy"]
            d["vy"] += 0.15
            d["life"] -= 1

            if d["life"] > 0:
                new_drops.append(d)

        self.droplets = new_drops

        # -----------------------------------------------------------
        # Natural random blinking
        # -----------------------------------------------------------
        if self.reaction is not None:

            self.blink = False
            self.blink_ticks = 0

        elif self.blink_ticks > 0:

            self.blink_ticks -= 1

            if self.blink_ticks <= 0:

                self.blink = False

                self.next_blink_ticks = random.randint(
                    BLINK_MIN_TICKS,
                    BLINK_MAX_TICKS
                )

        else:

            self.next_blink_ticks -= 1

            if self.next_blink_ticks <= 0:

                self.blink = True
                self.blink_ticks = max(
                    2,
                    int(
                        BLINK_DURATION_TICKS
                        / max(BLINK_EASE_SPEED, 0.1)
                    )
                )

        # -----------------------------------------------------------
        # WALKING STOP TRANSITION
        # -----------------------------------------------------------

        if (
            self.state == STATE_STAND
            and self.walk_stop_phase != 0.0
        ):
            target_phase = round(
                self.walk_stop_phase / math.pi
            ) * math.pi

            phase_delta = (
                target_phase
                - self.walk_stop_phase
            )

            self.walk_stop_phase += (
                phase_delta * 0.22
            )

            if abs(phase_delta) < 0.025:
                self.walk_stop_phase = 0.0
                self.leg_phase = 0.0

        # -----------------------------------------------------------
        # WALKING
        # -----------------------------------------------------------
        if self.state == STATE_WALK and not self.dragging:
            self.leg_phase += WALK_LEG_SWING	    
            target = None

            # Go Home movement has priority.
            if self.one_shot_target is not None:
                target = self.one_shot_target

            # Otherwise follow the screen edges.
            elif self.auto_walking and self.walk_waypoints:
                target = self.walk_waypoints[self.walk_index]

            if target is not None:

                dx = target[0] - self.x
                dy = target[1] - self.y

                distance = math.hypot(dx, dy)

                # ---------------------------------------------------
                # Reached waypoint
                # ---------------------------------------------------
                if distance <= WALK_SPEED:

                    self.x = target[0]
                    self.y = target[1]

                    # -----------------------------------------------
                    # GO HOME completed
                    # -----------------------------------------------
                    if self.one_shot_target is not None:

                        self.one_shot_target = None
                        self.walk_stop_phase = self.leg_phase
                        self.state = STATE_STAND

                        # Home is RIGHT-BOTTOM.
                        # Always face LEFT at Home.
                        self.direction = -1

                    # -----------------------------------------------
                    # Automatic walking
                    # -----------------------------------------------
                    elif self.auto_walking:

                        self.walk_index = (
                            self.walk_index + 1
                        ) % len(self.walk_waypoints)

                        next_target = (
                            self.walk_waypoints[
                                self.walk_index
                            ]
                        )

                        next_dx = (
                            next_target[0] - self.x
                        )

                        # ---------------------------------------------------
                        # Set facing direction for the next edge.
                        # ---------------------------------------------------
                        if abs(next_dx) > 1:
                            # Horizontal edge.
                            self.direction = (
                                1
                                if next_dx > 0
                                else -1
                            )

                        else:
                            # Vertical edge.
                            # Left side -> face RIGHT.
                            if self.x < (self.screen_w / 2):
                                self.direction = 1

                            # Right side -> face LEFT.
                            else:
                                self.direction = -1

                # ---------------------------------------------------
                # Move toward waypoint
                # ---------------------------------------------------
                else:

                    self.x += (
                        WALK_SPEED
                        * dx
                        / distance
                    )

                    self.y += (
                        WALK_SPEED
                        * dy
                        / distance
                    )

                    # ---------------------------------------------------
                    # Face the correct direction based on movement.
                    # Horizontal movement determines facing normally.
                    # Vertical movement uses the side of the screen.
                    # ---------------------------------------------------
                    if abs(dx) > 1:
                        self.direction = (
                            1
                            if dx > 0
                            else -1
                        )

                    elif abs(dy) > 1:
                        # Left side of screen -> face RIGHT.
                        if self.x < (self.screen_w / 2):
                            self.direction = 1

                        # Right side of screen -> face LEFT.
                        else:
                            self.direction = -1

                    # Footstep sound.
                    if (
                        self.frame
                        - self.last_walk_sound_frame
                        >= 16
                    ):
                        self.play_sound("walk")
                        self.last_walk_sound_frame = self.frame

                self.move(
                    int(self.x),
                    int(self.y)
                )

        # -----------------------------------------------------------
        # Mouse-hover eye movement disabled.
        # Eyes remain fixed unless a reaction changes them.
        # -----------------------------------------------------------
        self.attention_x = 0
        self.queue_draw()

        # -----------------------------------------------------------
        # Floating hearts
        # -----------------------------------------------------------
        new_hearts = []

        for heart in self.hearts:
            heart[1] -= 0.45
            heart[2] -= 1

            if heart[2] > 0:
                new_hearts.append(heart)

        self.hearts = new_hearts

        return True


    # ---------------------------------------------------------------
    # Drawing: shaded (gradient-filled) vector elephant, no external
    # image or GPU pipeline needed.
    # ---------------------------------------------------------------
    def on_draw(self, widget, cr):
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        base_x = 65 * DRAW_SCALE
        base_y = 95
        bob = 0

        if self.state == STATE_WALK:
            bob = (
                WALK_BODY_BOB
                * DRAW_SCALE
                * math.sin(self.leg_phase * 2.0)
            )

        elif self.state == STATE_STAND and self.walk_stop_phase != 0.0:
            bob = (
                1.5
                * DRAW_SCALE
                * math.sin(self.walk_stop_phase * 2.0)
            )

        elif self.state == STATE_SLEEP:
            bob = (
                SLEEP_BREATH_AMOUNT
                * DRAW_SCALE
                * math.sin(
                    self.frame * SLEEP_BREATH_SPEED
                )
            )

        elif self.reaction == "happy":
            # Gentle happy bounce.
            bob = (
                -HAPPY_BOUNCE_AMOUNT
                * DRAW_SCALE
                * 0.55
                * abs(
                    math.sin(
                        self.frame * 0.32
                    )
                )
            )

        elif self.reaction == "surprise":

            # Quick upward jump.
            bob = (
                -SURPRISE_BOUNCE_AMOUNT
                * DRAW_SCALE
                * 0.64
                * abs(
                    math.sin(
                        self.frame * 0.42
                    )
                )
            )


        elif self.reaction == "trunk_tickled":

            bob = (
                -0.5
                * DRAW_SCALE
                * abs(
                    math.sin(
                        self.frame * 0.35
                    )
                )
            )

        elif self.reaction == "head_tickled":

            bob = (
                -0.6
                * DRAW_SCALE
                * abs(
                    math.sin(
                        self.frame * 0.35
                    )
                )
            )

        elif self.reaction == "body_tickled":

            bob = 0

        elif self.reaction == "tail_tickled":

            bob = 0

        elif self.reaction == "foot_tapped":

            bob = 0	

        # soft contact shadow, grounds the figure
        cr.save()
        cr.translate(base_x, base_y + PET_H * 0.42)
        cr.scale(1, 0.28)
        cr.set_source_rgba(0, 0, 0, 0.22)
        cr.arc(0, 0, PET_W * 0.34, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        cr.save()
        cr.translate(base_x, base_y + bob)

        # Mirror the elephant according to its walking direction.
        if self.direction < 0:
            cr.scale(-1, 1)

        cr.scale(DRAW_SCALE, DRAW_SCALE)

        sit = self.state == STATE_SIT

        # -----------------------------------------------------------
        # Idle breathing
        # -----------------------------------------------------------
        breathe_amt = 0.0

        if (
            self.state in (
                STATE_STAND,
                STATE_SIT,
                STATE_SLEEP
            )
            and self.reaction is None
            and self.action is None
        ):
            breathe_amt = (
                0.8
                * math.sin(
                    self.frame * 0.035
                )
            )

        if self.state == STATE_SLEEP:
            sleep_head_y = -6

            self._draw_body(
                cr,
                sit=sit,
                sleeping=True,
                breathe_amt=breathe_amt
            )

            self._draw_ears(
                cr,
                head_y=sleep_head_y,
                flap_amt=EAR_IDLE_FLAP * 0.5
            )

            self._draw_head(
                cr,
                head_y=sleep_head_y,
                sleeping=True
            )

            self._draw_trunk(
                cr,
                head_y=sleep_head_y,
                sit=False
            )

            self._draw_face(
                cr,
                head_y=sleep_head_y,
                sit=False,
                sleeping=True
            )

            # Sleeping closed eyes
            cr.set_source_rgb(0.08, 0.08, 0.08)
            cr.set_line_width(1.5)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)

            # Sleeping closed eyelids
            cr.set_source_rgb(
                0.08,
                0.08,
                0.08
            )

            cr.set_line_width(1.4)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)

            # Left closed eye
            cr.move_to(
                12,
                sleep_head_y - 3
            )

            cr.curve_to(
                13.2,
                sleep_head_y - 1.5,
                15.8,
                sleep_head_y - 1.5,
                17,
                sleep_head_y - 3
            )

            # Right closed eye
            cr.move_to(
                25,
                sleep_head_y - 3
            )

            cr.curve_to(
                26.2,
                sleep_head_y - 1.5,
                28.8,
                sleep_head_y - 1.5,
                30,
                sleep_head_y - 3
            )

            cr.stroke()

            cr.stroke()

            # Small sleeping "Z"
            z_phase = self.frame % 60

            z_offset = z_phase * 0.35

            z_alpha = (
                0.35
                + 0.50 * (
                    1.0
                    - (z_phase / 60.0)
                )
            )

            cr.set_source_rgba(
                1,
                1,
                1,
                z_alpha
            )

            cr.select_font_face("Sans")
            cr.set_font_size(11)

            cr.move_to(
                24 + math.sin(self.frame * 0.08) * 1.5,
                -26 - z_offset
            )

            cr.show_text("Z")
        else:
            head_y = -10

            if sit:
                head_y += SIT_HEAD_DROP

            head_shake = 0.0

            if self.reaction == "head_tickled":
                head_shake = (
                    1.2
                    * math.sin(
                        self.frame * 0.42
                    )
                )

            elif self.reaction == "surprise":
                head_shake = (
                    0.45
                    * math.sin(
                        self.frame * 0.55
                    )
                )
            # -----------------------------------------------------------
            # Walking head movement
            # -----------------------------------------------------------
            if self.state == STATE_WALK:
                head_y += (
                    0.16
                    * math.sin(
                        self.leg_phase
                    )
                )
            # -----------------------------------------------------------
            # Idle head movement
            # -----------------------------------------------------------
            if (
                self.state in (
                    STATE_STAND,
                    STATE_SIT
                )
                and self.reaction is None
                and self.action is None
                and self.idle_reaction_ticks <= 0
            ):
                head_y += (
                    0.20
                    * math.sin(
                        self.frame * 0.025
                    )
                )

            self._draw_tail(cr, sit)
            self._draw_legs(cr, sit)
            self._draw_body(
                cr,
                sit=sit,
                sleeping=False,
                breathe_amt=breathe_amt
            )

            if self.state == STATE_WALK:
                flap_amt = (
                    EAR_WALK_FLAP
                    * math.sin(
                        self.leg_phase
                    )
                )
            else:
                flap_amt = (
                    EAR_IDLE_FLAP
                    * math.sin(
                        self.frame * 0.08
                    )
                )

            if self.action == "flap":

                flap_amt = (
                    16
                    * math.sin(
                        self.frame * 0.5
                    )
                )

            elif self.reaction == "happy":

                flap_amt = (
                    9
                    * math.sin(
                        self.frame * 0.45
                    )
                )

            elif self.reaction == "surprise":

                flap_amt = (
                    14
                    * math.sin(
                        self.frame * 0.65
                    )
                )

            elif self.reaction == "ear_tickled":

                flap_amt = (
                    12
                    * math.sin(
                        self.frame * 0.58
                    )
                )

            elif (
                self.state == STATE_STAND
                and self.idle_reaction_type == "ear"
                and self.idle_reaction_ticks > 0
            ):

                flap_amt = (
                    EAR_IDLE_FLAP
                    * 1.17
                    * math.sin(
                        self.frame * 0.22
                    )
                )

            # Side-profile elephant layering
            self._draw_ears(cr, head_y, flap_amt)
            self._draw_head(
                cr,
                head_y,
                sleeping=False,
                shake_x=head_shake
            )
            self._draw_trunk(cr, head_y, sit)
            self._draw_face(
                cr,
                head_y,
                sit,
                shake_x=head_shake
            )

            # -------------------------------------------------------
            # Reaction speech bubble
            # -------------------------------------------------------
            if self.reaction_text:

                cr.save()

                # The elephant may be mirrored when facing left.
                # Cancel the mirror so text remains readable.
                if self.direction < 0:
                    cr.scale(-1, 1)

                # ---------------------------------------------------
                # Text settings
                # ---------------------------------------------------
                cr.select_font_face(
                    "Sans",
                    cairo.FONT_SLANT_NORMAL,
                    cairo.FONT_WEIGHT_BOLD
                )

                cr.set_font_size(7)

                text = self.reaction_text

                # Get the actual size of the text.
                extents = cr.text_extents(text)

                text_width = extents.width
                text_height = extents.height

                # Padding around text.
                padding_x = 6
                padding_y = 4

                bubble_w = text_width + (padding_x * 2)
                bubble_h = text_height + (padding_y * 2)

                # Position above the elephant.
                bubble_x = -50
                bubble_y = -40

                radius = 5

                # ---------------------------------------------------
                # White rounded bubble
                # ---------------------------------------------------
                cr.set_source_rgba(
                    1.0,
                    1.0,
                    1.0,
                    0.97
                )

                cr.new_path()

                cr.arc(
                    bubble_x + radius,
                    bubble_y + radius,
                    radius,
                    math.pi,
                    1.5 * math.pi
                )

                cr.arc(
                    bubble_x + bubble_w - radius,
                    bubble_y + radius,
                    radius,
                    1.5 * math.pi,
                    2 * math.pi
                )

                cr.arc(
                    bubble_x + bubble_w - radius,
                    bubble_y + bubble_h - radius,
                    radius,
                    0,
                    0.5 * math.pi
                )

                cr.arc(
                    bubble_x + radius,
                    bubble_y + bubble_h - radius,
                    radius,
                    0.5 * math.pi,
                    math.pi
                )

                cr.close_path()
                cr.fill()

                # ---------------------------------------------------
                # Bubble pointer
                # ---------------------------------------------------
                cr.move_to(
                    bubble_x + bubble_w * 0.50 - 3,
                    bubble_y + bubble_h
                )

                cr.line_to(
                    bubble_x + bubble_w * 0.50,
                    bubble_y + bubble_h + 4
                )

                cr.line_to(
                    bubble_x + bubble_w * 0.50 + 3,
                    bubble_y + bubble_h
                )

                cr.close_path()
                cr.fill()

                # ---------------------------------------------------
                # Text
                # ---------------------------------------------------
                cr.set_source_rgb(
                    0.10,
                    0.10,
                    0.10
                )

                text_x = (
                    bubble_x
                    + (bubble_w - text_width) / 2
                    - extents.x_bearing
                )

                text_y = (
                    bubble_y
                    + (bubble_h - text_height) / 2
                    - extents.y_bearing
                )

                cr.move_to(
                    text_x,
                    text_y
                )

                cr.show_text(text)

                cr.restore()

            # -------------------------------------------------------
            # Floating hearts
            # -------------------------------------------------------
            for hx, hy, life in self.hearts:

                alpha = max(
                    0.0,
                    min(1.0, life / HEART_TICKS)
                )

                cr.save()

                cr.set_source_rgba(
                    0.95,
                    0.20,
                    0.30,
                    alpha
                )

                # Simple heart shape
                cr.move_to(
                    hx,
                    hy + 3
                )

                cr.curve_to(
                    hx - 5,
                    hy - 2,
                    hx - 5,
                    hy - 7,
                    hx - 2,
                    hy - 7
                )

                cr.curve_to(
                    hx,
                    hy - 7,
                    hx,
                    hy - 4,
                    hx,
                    hy - 3
                )

                cr.curve_to(
                    hx,
                    hy - 4,
                    hx,
                    hy - 7,
                    hx + 3,
                    hy - 7
                )

                cr.curve_to(
                    hx + 6,
                    hy - 7,
                    hx + 5,
                    hy - 2,
                    hx,
                    hy + 3
                )

                cr.fill()

                cr.restore()

            # -------------------------------------------------------
            # Food
            # -------------------------------------------------------
            if self.action == "eat" and self.food_type:

                progress = (
                    FOOD_VISIBLE_TICKS - self.food_ticks_left
                ) / FOOD_VISIBLE_TICKS

                # Same path as the working Apple animation.
                food_x = 48 - progress * 25

                food_y = (
                    10
                    - progress * 6
                    - FOOD_BOUNCE_AMOUNT
                    * math.sin(progress * math.pi)
                )

                self._draw_food(
                    cr,
                    self.food_type,
                    food_x,
                    food_y
                )

            for d in self.droplets:
                alpha = max(0.0, d["life"] / 28)
                cr.set_source_rgba(0.35, 0.65, 0.9, alpha * 0.85)
                cr.arc(d["x"], d["y"], 2.2, 0, 2 * math.pi)
                cr.fill()

            if self.action == "trumpet":
                cr.set_source_rgba(1, 1, 1, 0.9)
                cr.select_font_face("Sans")
                cr.set_font_size(13)
                cr.move_to(20, head_y - 44 - 4 * math.sin(self.frame * 0.3))
                cr.show_text("\u266A")

        cr.restore()

        if self.action in GESTURE_ICONS and self.action != "reminder":
            self.draw_icon_badge(cr, GESTURE_ICONS[self.action])

        if self.action == "reminder":
            self.draw_bubble(cr, "\U0001F4A7 " + self.reminder_text)

        return False

    def _draw_food(self, cr, food_type, x, y):

        # -----------------------------------------------------------
        # APPLE
        # -----------------------------------------------------------
        if food_type == "apple":

            cr.set_source_rgb(
                0.85,
                0.12,
                0.12
            )

            cr.arc(
                x,
                y,
                5,
                0,
                2 * math.pi
            )

            cr.fill()

            # Small leaf
            cr.set_source_rgb(
                0.15,
                0.55,
                0.20
            )

            cr.save()

            cr.translate(
                x + 2,
                y - 5
            )

            cr.rotate(
                math.radians(-25)
            )

            cr.scale(
                1.0,
                0.55
            )

            cr.arc(
                0,
                0,
                3,
                0,
                2 * math.pi
            )

            cr.fill()

            cr.restore()

        # -----------------------------------------------------------
        # BANANA
        # -----------------------------------------------------------
        elif food_type == "banana":

            cr.save()

            cr.translate(
                x,
                y
            )

            cr.rotate(
                math.radians(-18)
            )

            # Dark outer part
            cr.set_line_width(5.5)

            cr.set_line_cap(
                cairo.LINE_CAP_ROUND
            )

            cr.set_source_rgb(
                0.72,
                0.52,
                0.08
            )

            cr.move_to(
                -7,
                0
            )

            cr.curve_to(
                -3,
                5,
                3,
                5,
                8,
                -1
            )

            cr.stroke()

            # Yellow inner part
            cr.set_line_width(3.8)

            cr.set_source_rgb(
                0.95,
                0.78,
                0.12
            )

            cr.move_to(
                -7,
                0
            )

            cr.curve_to(
                -3,
                5,
                3,
                5,
                8,
                -1
            )

            cr.stroke()

            # Banana tips
            cr.set_source_rgb(
                0.30,
                0.20,
                0.08
            )

            cr.arc(
                -8,
                0,
                1.5,
                0,
                2 * math.pi
            )

            cr.fill()

            cr.arc(
                9,
                -1,
                1.5,
                0,
                2 * math.pi
            )

            cr.fill()

            cr.restore()

        # -----------------------------------------------------------
        # CARROT
        # -----------------------------------------------------------
        elif food_type == "carrot":

            cr.save()

            cr.translate(
                x,
                y
            )

            cr.rotate(
                math.radians(12)
            )

            # Orange carrot
            cr.set_source_rgb(
                0.95,
                0.38,
                0.05
            )

            cr.move_to(
                -3,
                -5
            )

            cr.curve_to(
                4,
                -5,
                5,
                -1,
                1,
                6
            )

            cr.curve_to(
                0,
                9,
                -2,
                9,
                -4,
                5
            )

            cr.curve_to(
                -6,
                1,
                -6,
                -3,
                -3,
                -5
            )

            cr.close_path()

            cr.fill()

            # Green leaves
            cr.set_source_rgb(
                0.12,
                0.55,
                0.16
            )

            cr.set_line_width(
                2.2
            )

            cr.set_line_cap(
                cairo.LINE_CAP_ROUND
            )

            cr.move_to(
                -2,
                -5
            )

            cr.line_to(
                -5,
                -10
            )

            cr.move_to(
                0,
                -5
            )

            cr.line_to(
                0,
                -11
            )

            cr.move_to(
                2,
                -5
            )

            cr.line_to(
                5,
                -10
            )

            cr.stroke()

            cr.restore()

    # ---------------------------------------------------------------
    def _draw_tail(self, cr, sit):

        cr.save()

        if self.reaction == "tail_tickled":

            sway = (
                5.5
                * math.sin(
                    self.frame * 0.32
                )
            )

        elif self.state == STATE_WALK:

            sway = TAIL_WALK_SWING * math.sin(
                self.leg_phase + math.pi
            )

        elif self.state == STATE_SLEEP:

            sway = 0.8 * math.sin(
                self.frame * 0.025
            )

        elif sit:

            sway = 0.5 * math.sin(
                self.frame * 0.025
            )

        else:

            if self.idle_reaction_type == "tail":
                sway = (
                    4.0
                    * math.sin(
                        self.frame * 0.20
                    )
                )
            else:
                sway = (
                    1.2
                    * math.sin(
                        self.frame * 0.025
                    )
                )

        cr.set_line_width(2.5)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)

        # Tail starts from the rear of the body.
        cr.move_to(-32, 13)

        cr.curve_to(
            -40,
            18,
            -40,
            29 + sway,
            -34,
            34 + sway
        )

        cr.stroke()

        # Tail tip
        draw_shaded_ellipse(
            cr,
            -34,
            35 + sway,
            2.8,
            2.8,
            SKIN_LIGHT,
            SKIN_DARK,
            (0.20, 0.20, 0.22)
        )

        cr.restore()

    def _draw_legs(self, cr, sit):
        foot_tap = 0.0

        if self.reaction == "foot_tapped":
            foot_tap = (
                2.2
                * math.sin(
                    self.frame * 0.28	
                )
            )
        #------------------------------------------------------------
        # SITTING
        # -----------------------------------------------------------
        if sit:

            positions = (
                (-15, 40),
                (-2, 41),
                (12, 40),
            )

            for x, y in positions:

                tap = 0.0

                # Tap the front/right foot during the foot reaction.
                if (
                    self.reaction == "foot_tapped"
                    and x == 12
                ):
                    tap = foot_tap * 0.75

                draw_shaded_ellipse(
                    cr,
                    x + tap,
                    y,
                    4.5,
                    6.0,
                    SKIN_LIGHT,
                    SKIN,
                    SKIN_DARK
                )

                draw_shaded_ellipse(
                    cr,
                    x + 1 + tap,
                    y + 6,
                    5.5,
                    2.5,
                    SKIN_LIGHT,
                    SKIN_DARK,
                    (0.22, 0.23, 0.25)
                )

            return

        # -----------------------------------------------------------
        # STANDING / WALKING
        # -----------------------------------------------------------

        if self.state == STATE_WALK:
            phase = self.leg_phase
        elif self.state == STATE_STAND:
            phase = self.walk_stop_phase
        else:
            phase = 0.0

        left = math.sin(phase)
        right = math.sin(phase + math.pi)

        positions = (
            (-20, 37, left),
            (-8, 38, right),
            (10, 38, right),
            (22, 37, left),
        )

        for x, y, movement in positions:

            swing = movement * 1.25

            lift = 0.0

            if self.state == STATE_WALK:
                lift = max(0.0, movement) * 0.55

            if self.reaction == "foot_tapped":
                if x == 22:
                    swing += foot_tap

            leg_x = x + swing
            leg_y = y - lift

            draw_shaded_ellipse(
                cr,
                leg_x,
                leg_y,
                4.5,
                8.0,
                SKIN_LIGHT,
                SKIN,
                SKIN_DARK
            )

            draw_shaded_ellipse(
                cr,
                leg_x,
                leg_y + 8,
                5.5,
                2.5,
                SKIN_LIGHT,
                SKIN_DARK,
                (0.22, 0.23, 0.25)
            )        



    def _draw_body(self, cr, sit, sleeping, breathe_amt=0.0):
        body_shake = 0.0

        if self.reaction == "body_tickled":
            body_shake = (
                1.8
                * math.sin(
                    self.frame * 0.45
                )
            )

        if sleeping:

            draw_shaded_ellipse(
                cr,
                -2 + body_shake,
                25 + breathe_amt,
                35,
                22,
                SKIN_LIGHT,
                SKIN,
                SKIN_DARK
            )

        elif sit:
            # Lower and slightly wider body for sitting.
            draw_shaded_ellipse(
                cr,
                -3 + body_shake,
                23 + SIT_BODY_DROP + breathe_amt,
                36,
                23,
                SKIN_LIGHT,
                SKIN,
                SKIN_DARK
            )

        else:

            # Normal standing body.
            draw_shaded_ellipse(
                cr,
                -3 + body_shake,
                21 + breathe_amt,
                34,
                21,
                SKIN_LIGHT,
                SKIN,
                SKIN_DARK
            )

        # Soft belly highlight
        cr.set_source_rgba(
            1,
            1,
            1,
            0.18
        )

        cr.arc(
            -1 + body_shake,
            24 + breathe_amt,
            10,
            0,
            2 * math.pi
        )

        cr.fill()

    def _draw_ears(self, cr, head_y, flap_amt):
        # -----------------------------------------------------------
        # Rear ear
        # -----------------------------------------------------------
        cr.save()

        cr.translate(5, head_y - 1)

        # Rear ear stays mostly still.
        cr.rotate(0)

        shaded_fill(
            cr,
            3,
            5,
            16,
            21,
            EAR_LIGHT,
            EAR_DARK,
            (0.22, 0.23, 0.25),
            light_offset=(-0.3, -0.3)
        )

        cr.move_to(3, -13)
        cr.curve_to(
            -9, -14,
            -14, -5,
            -12, 6
        )
        cr.curve_to(
            -10, 17,
            -3, 23,
            5, 19
        )
        cr.curve_to(
            12, 15,
            14, 5,
            11, -4
        )
        cr.curve_to(
            10, -10,
            7, -13,
            3, -13
        )
        cr.close_path()
        cr.fill()

        cr.restore()


        # -----------------------------------------------------------
        # Main/front ear
        # -----------------------------------------------------------
        cr.save()

        cr.translate(2, head_y - 1)

        # Normal ear movement.
        # During idle reaction, only the selected ear moves.
        ear_flap = flap_amt

        if (
            self.state == STATE_STAND
            and self.idle_reaction_type == "ear"
            and self.idle_reaction_ticks > 0
        ):
            ear_flap = (
                flap_amt
                * math.sin(
                    self.frame * 0.35
                )
            )

        cr.rotate(
            math.radians(
                ear_flap * 0.35
            )
        )

        # Outer ear
        shaded_fill(
            cr,
            -1,
            4,
            22,
            25,
            EAR_LIGHT,
            EAR_DARK,
            (0.22, 0.23, 0.25),
            light_offset=(-0.3, -0.3)
        )

        cr.move_to(-1, -20)
        cr.curve_to(
            -18, -21,
            -25, -8,
            -23, 6
        )
        cr.curve_to(
            -21, 20,
            -10, 27,
            2, 22
        )
        cr.curve_to(
            12, 17,
            16, 4,
            12, -8
        )
        cr.curve_to(
            9, -17,
            5, -21,
            -1, -20
        )
        cr.close_path()
        cr.fill()

        # Inner ear
        cr.set_source_rgba(
            SKIN_LIGHT[0],
            SKIN_LIGHT[1],
            SKIN_LIGHT[2],
            0.38
        )

        cr.move_to(-2, -14)
        cr.curve_to(
            -13, -14,
            -18, -5,
            -16, 5
        )
        cr.curve_to(
            -14, 15,
            -7, 20,
            0, 16
        )
        cr.curve_to(
            7, 12,
            9, 3,
            7, -6
        )
        cr.curve_to(
            6, -11,
            3, -14,
            -2, -14
        )
        cr.close_path()
        cr.fill()

        cr.restore()

    def _draw_trunk(self, cr, head_y, sit):

        if self.action in (
            "wave",
            "spray",
            "trumpet",
            "eat"
        ):

            raise_amt = (
                28
                + 3
                * math.sin(
                    self.frame * 0.25
                )
            )

            if self.reaction == "happy":

                raise_amt += (
                    2.5
                    * math.sin(
                        self.frame * 0.55
                    )
                )

            elif self.reaction == "surprise":

                raise_amt += (
                    5.0
                    * math.sin(
                        self.frame * 0.8
                    )
                )

            p0 = (
                29,
                head_y + 7
            )

            p1 = (
                38,
                head_y - raise_amt * 0.45
            )

            p2 = (
                42,
                head_y - raise_amt
            )

            tip_r = (
                3.6
                if self.action == "trumpet"
                else 3.0
            )

        else:

            if self.state == STATE_WALK:

                sway = (
                    TRUNK_WALK_SWING
                    * math.sin(
                        self.leg_phase + math.pi
                    )
                )

            else:

                sway = (
                    TRUNK_IDLE_SWING
                    * math.sin(
                        self.frame * 0.05
                    )
                )

            # Trunk tickle reaction
            if self.reaction == "trunk_tickled":

                sway += (
                    5.0
                    * math.sin(
                        self.frame * 0.42
                    )
                )

            # Random idle trunk movement
            if (
                self.state == STATE_STAND
                and self.idle_reaction_type == "trunk"
                and self.idle_reaction_ticks > 0
            ):

                sway += (
                    1.5
                    * math.sin(
                        self.frame * 0.18
                    )
                )

            # Normal downward trunk
            p0 = (
                29,
                head_y + 6
            )

            p1 = (
                35 + sway,
                head_y + 18
            )

            p2 = (
                42 + sway,
                head_y + 30
            )

            tip_r = 3.0

        draw_taper(
            cr,
            p0,
            p1,
            p2,
            SKIN_LIGHT,
            SKIN,
            SKIN_DARK,
            segments=18,
            base_r=7.0,
            tip_r=tip_r
        )

    def _draw_head(
        self,
        cr,
        head_y,
        sleeping,
        shake_x=0.0
    ):
        # Head sits toward the FRONT of the body.
        head_x = 18 + shake_x

        radius_x = 18 if not sleeping else 16
        radius_y = 17 if not sleeping else 15

        draw_shaded_ellipse(
            cr,
            head_x,
            head_y,
            radius_x,
            radius_y,
            SKIN_LIGHT,
            SKIN,
            SKIN_DARK
        )

    def _draw_face(
        self,
        cr,
        head_y,
        sit,
        shake_x=0.0,
        sleeping=False
    ):
        head_x = 18 + shake_x

        # One visible eye, side-profile style.
        ex = head_x + 5
        ey = head_y - 3

        if (
            self.state == STATE_WALK
            and self.reaction is None
            and not self.blink
        ):
            ex += (
                0.6
                * math.sin(
                    self.leg_phase
                )
            )

        # -----------------------------------------------------------
        # Eye
        # -----------------------------------------------------------
        # Do not draw the normal eye while sleeping.
        # Sleeping eyes are drawn separately by on_draw().
        if sleeping:
            return

        if self.blink:

            cr.set_source_rgb(
                0.08,
                0.08,
                0.08
            )

            cr.set_line_width(1.6)

            cr.move_to(
                ex - 3,
                ey
            )

            cr.curve_to(
                ex - 1.5,
                ey + 1.0,
                ex + 1.5,
                ey + 1.0,
                ex + 3,
                ey
            )

            cr.stroke()

        else:

            # Normal eye is small.
            # Surprise reaction makes the eye larger.
            if self.reaction == "surprise":
                eye_radius = 4.8

            elif self.reaction == "happy":
                eye_radius = 3.2

            else:
                eye_radius = 2.8

            cr.set_source_rgb(
                0.08,
                0.08,
                0.08
            )

            cr.arc(
                ex,
                ey,
                eye_radius,
                0,
                2 * math.pi
            )

            cr.fill()

            # Eye highlight
            if self.reaction == "surprise":
                highlight_radius = 1.2

            elif self.reaction == "happy":
                highlight_radius = 1.1

            else:
                highlight_radius = 0.9

            cr.set_source_rgba(
                1,
                1,
                1,
                0.95
            )

            cr.arc(
                ex - highlight_radius,
                ey - highlight_radius,
                highlight_radius,
                0,
                2 * math.pi
            )

            cr.fill()	

        # -----------------------------------------------------------
        # Cheek / blush
        # -----------------------------------------------------------
        if self.reaction == "happy":

            cr.set_source_rgba(
                BLUSH[0],
                BLUSH[1],
                BLUSH[2],
                0.70
            )

            cheek_radius = 3.8

        elif self.reaction == "surprise":

            cr.set_source_rgba(
                BLUSH[0],
                BLUSH[1],
                BLUSH[2],
                0.55
            )

            cheek_radius = 3.4

        else:

            cr.set_source_rgba(
                BLUSH[0],
                BLUSH[1],
                BLUSH[2],
                0.45
            )

            cheek_radius = 3.2

        cr.arc(
            head_x + 8,
            head_y + 7,
            cheek_radius,
            0,
            2 * math.pi
        )

        cr.fill()


        # Small tusk
        cr.set_source_rgb(0.96, 0.96, 0.92)

        cr.move_to(head_x + 12, head_y + 8)
        cr.curve_to(
            head_x + 17,
            head_y + 10,
            head_x + 16,
            head_y + 15,
            head_x + 13,
            head_y + 16
        )
        cr.curve_to(
            head_x + 14,
            head_y + 12,
            head_x + 13,
            head_y + 10,
            head_x + 12,
            head_y + 8
        )
        cr.close_path()
        cr.fill()

        # -----------------------------------------------------------
        # Mouth / expression
        # -----------------------------------------------------------
        cr.set_source_rgb(0.35, 0.22, 0.24)
        cr.set_line_width(1.4)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if self.action == "trumpet":
            cr.arc(
                head_x + 8,
                head_y + 12,
                3.2,
                0,
                math.pi
            )

        elif self.action == "eat":
            cr.arc(
                head_x + 8,
                head_y + 12,
                3.5,
                0,
                math.pi
            )


        elif self.reaction == "happy":

            cr.arc(
                head_x + 8,
                head_y + 12,
                4.5,
                0,
                math.pi
            )

            cr.stroke()

        elif self.reaction == "surprise":

            cr.arc(
                head_x + 8,
                head_y + 12,
                3.8,
                0,
                2 * math.pi
            )

            cr.fill()

        elif self.reaction == "trunk_tickled":

            cr.arc(
                head_x + 8,
                head_y + 12,
                3.0,
                0,
                2 * math.pi
            )

            cr.fill()

        elif self.reaction == "head_tickled":

            cr.arc(
                head_x + 8,
                head_y + 12,
                2.8,
                0,
                math.pi
            )

            cr.stroke()

        elif self.reaction == "body_tickled":

            cr.arc(
                head_x + 8,
                head_y + 12,
                3.2,
                0,
                math.pi
            )

            cr.stroke()	

        else:
            cr.set_line_width(1.3)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)

            cr.move_to(
                head_x + 6,
                head_y + 12
            )

            cr.curve_to(
                head_x + 8,
                head_y + 14,
                head_x + 10,
                head_y + 14,
                head_x + 12,
                head_y + 12
            )

            cr.stroke()

    # ---------------------------------------------------------------
    def draw_icon_badge(self, cr, icon):
        cx = WIN_W / 2 + PET_W * 0.35
        cy = BUBBLE_H + PET_H * 0.22
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.arc(cx, cy, 13, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.2, 0.2, 0.2, 1)
        cr.set_line_width(1)
        cr.arc(cx, cy, 13, 0, 2 * math.pi)
        cr.stroke()
        cr.select_font_face("Sans")
        cr.set_font_size(14)
        ext = cr.text_extents(icon)
        cr.move_to(cx - ext.width / 2 - ext.x_bearing, cy - ext.height / 2 - ext.y_bearing)
        cr.show_text(icon)

    def draw_bubble(self, cr, text):
        cr.select_font_face("Sans")
        cr.set_font_size(14)
        extents = cr.text_extents(text)
        pad_x, pad_y = 10, 8
        bw = extents.width + pad_x * 2
        bh = extents.height + pad_y * 2
        bx = max(4, min(WIN_W - bw - 4, WIN_W / 2 - bw / 2))
        by = 2

        radius = 10
        cr.new_path()
        cr.arc(bx + radius, by + radius, radius, math.pi, 1.5 * math.pi)
        cr.arc(bx + bw - radius, by + radius, radius, 1.5 * math.pi, 2 * math.pi)
        cr.arc(bx + bw - radius, by + bh - radius, radius, 0, 0.5 * math.pi)
        cr.arc(bx + radius, by + bh - radius, radius, 0.5 * math.pi, math.pi)
        cr.close_path()
        cr.set_source_rgba(0.10, 0.55, 0.85, 0.92)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.move_to(WIN_W / 2 - 6, by + bh)
        cr.line_to(WIN_W / 2 + 6, by + bh)
        cr.line_to(WIN_W / 2, by + bh + 6)
        cr.close_path()
        cr.set_source_rgba(0.10, 0.55, 0.85, 0.92)
        cr.fill()

        cr.set_source_rgb(1, 1, 1)
        cr.move_to(bx + pad_x, by + pad_y + extents.height)
        cr.show_text(text)


def main():
    win = DesktopPet()
    win.show_all()

    # Handle Ctrl+C cleanly
    def handle_sigint(signum, frame):
        Gtk.main_quit()

    signal.signal(signal.SIGINT, handle_sigint)

    Gtk.main()


if __name__ == "__main__":
    main()
