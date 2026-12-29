"""Constants, color palettes, states, moods, and animation tuning."""

from __future__ import annotations

import os

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(PACKAGE_DIR)
SOUND_DIR = os.path.join(PROJECT_DIR, "sounds")

# Timing
TICK_MS = 40  # 25 FPS
AUTO_HIDE_MS = 400
MANUAL_HIDE_SAFETY_MS = 12_000
EDGE_MARGIN = 0

# Action / reaction durations (in ticks at 25 FPS)
GESTURE_TICKS = 90
FEED_TICKS = 120
FOOD_VISIBLE_TICKS = 85
REACTION_TICKS = 45
HEART_TICKS = 50
SPARKLE_TICKS = 45
SURPRISE_TICKS = 32
TRUNK_REACTION_TICKS = 34
EAR_REACTION_TICKS = 34
HEAD_REACTION_TICKS = 32
BODY_REACTION_TICKS = 32
TAIL_REACTION_TICKS = 38
FOOT_REACTION_TICKS = 38

BLINK_MIN_TICKS = 75
BLINK_MAX_TICKS = 180
BLINK_DURATION_TICKS = 6
SLEEPY_BLINK_MIN_TICKS = 55
SLEEPY_BLINK_MAX_TICKS = 110

IDLE_REACTION_MIN_TICKS = 26
IDLE_REACTION_MAX_TICKS = 48
IDLE_INTERVAL_MIN_TICKS = 420
IDLE_INTERVAL_MAX_TICKS = 850

INTERACTION_MEMORY_TICKS = 300
INTERACTION_COOLDOWN_TICKS = 160
TIME_CHECK_INTERVAL_TICKS = 600

# Water reminder defaults & timing
REMINDER_DISPLAY_TICKS = 450  # 18 s inline bubble before gentle auto-dismiss
REMINDER_DEFAULT_TEXT = "Time for water!"

# Animation tuning
WALK_LEG_SWING = 0.14
WALK_BODY_BOB = 0.55
WALK_SOUND_INTERVAL_FRAMES = 16

SIT_BODY_DROP = 4.0
SIT_HEAD_DROP = 3.0

SLEEP_BREATH_SPEED = 0.12
SLEEP_BREATH_AMOUNT = 1.25

TAIL_WALK_SWING = 5.0
EAR_IDLE_FLAP = 3.0
EAR_WALK_FLAP = 5.0
TRUNK_IDLE_SWING = 1.5
TRUNK_WALK_SWING = 3.0

HAPPY_BOUNCE_AMOUNT = 2.4
SURPRISE_BOUNCE_AMOUNT = 6.0
FOOD_BOUNCE_AMOUNT = 3.0

# States
STATE_WALK = "walk"
STATE_STAND = "stand"
STATE_SIT = "sit"
STATE_SLEEP = "sleep"
VALID_STATES = (STATE_WALK, STATE_STAND, STATE_SIT, STATE_SLEEP)

# Moods
MOOD_HAPPY = "happy"
MOOD_NEUTRAL = "neutral"
MOOD_SLEEPY = "sleepy"
MOOD_EXCITED = "excited"
VALID_MOODS = (MOOD_HAPPY, MOOD_NEUTRAL, MOOD_SLEEPY, MOOD_EXCITED)

# Time periods
TIME_MORNING = "morning"
TIME_DAY = "day"
TIME_EVENING = "evening"
TIME_NIGHT = "night"

# Body-part interactions
INTERACTION_NONE = "none"
INTERACTION_HEAD = "head"
INTERACTION_EAR = "ear"
INTERACTION_TRUNK = "trunk"
INTERACTION_BODY = "body"
INTERACTION_FOOT = "foot"
INTERACTION_TAIL = "tail"

# Foods & gestures
FOOD_TYPES = ("apple", "banana", "carrot")
GESTURE_TYPES = ("wave", "flap", "spray", "trumpet")

# Sound map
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

# Per-sound minimum gap in seconds so repeated clicks/steps stay clean
SOUND_COOLDOWNS = {
    "walk": 0.45,
    "click": 0.08,
    "spray": 0.6,
    "trumpet": 0.8,
    "wave": 0.5,
    "flap": 0.5,
    "reminder": 2.0,
}

# Sculpted baby-elephant palette (RGB floats 0..1)
SKIN = (0.59, 0.61, 0.65)
SKIN_LIGHT = (0.86, 0.88, 0.91)
SKIN_DARK = (0.33, 0.36, 0.40)
SKIN_DEEP = (0.21, 0.23, 0.26)
EAR_LIGHT = (0.68, 0.70, 0.74)
EAR_DARK = (0.39, 0.41, 0.46)
INNER_EAR_LIGHT = (0.91, 0.76, 0.78)
INNER_EAR_BASE = (0.82, 0.64, 0.67)
INNER_EAR_DARK = (0.66, 0.50, 0.53)
BLUSH = (0.94, 0.54, 0.56)
TOENAIL = (0.92, 0.91, 0.88)
TUSK = (0.97, 0.96, 0.91)
EYE_DARK = (0.08, 0.09, 0.11)
MOUTH_COLOR = (0.35, 0.21, 0.24)
RIM_LIGHT = (0.95, 0.97, 1.0)

GESTURE_ICONS = {
    "wave": "\U0001F44B",
    "flap": "\U0001F442",
    "spray": "\U0001F4A6",
    "trumpet": "\U0001F4E3",
    "eat": "\U0001F34E",
}
