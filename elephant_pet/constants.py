"""Constants, themes, outfits, XP unlocks, states, moods, and animation tuning."""

from __future__ import annotations

import os
from dataclasses import dataclass

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(PACKAGE_DIR)
SOUND_DIR = os.path.join(PROJECT_DIR, "sounds")
ASSET_DIR = os.path.join(PROJECT_DIR, "assets")
VALID_PET_STYLES = ("photo", "vector")

# Timing
TICK_MS = 40  # 25 FPS
AUTO_HIDE_MS = 400
MANUAL_HIDE_SAFETY_MS = 12_000
EDGE_MARGIN = 0

# Action / reaction durations (in ticks at 25 FPS)
GESTURE_TICKS = 90
DANCE_TICKS = 140
YAWN_TICKS = 95
BUBBLES_TICKS = 120
NAMASKARAM_TICKS = 85
SPIN_TICKS = 60
EYE_BREAK_SECONDS = 20
EYE_BREAK_TICKS = EYE_BREAK_SECONDS * 25
FEED_TICKS = 130
FOOD_VISIBLE_TICKS = 95
TOY_TICKS = 145
REACTION_TICKS = 45
HEART_TICKS = 50
SPARKLE_TICKS = 45
CONFETTI_TICKS = 75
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

# XP rewards
XP_WATER = 15
XP_BREAK = 10
XP_FOCUS = 30
XP_FEED = 10
XP_PLAY = 5
XP_FETCH = 12
MAX_LEVEL = 10

# Reminder timing & messages (0 = stay visible until the user chooses an action)
REMINDER_DISPLAY_TICKS = 0
REMINDER_DEFAULT_TEXT = "Time for water!"
BREAK_MESSAGES = (
    "Blink & relax eyes!",
    "Stretch your shoulders!",
    "Look 20ft away (20s)!",
    "Check your posture!",
)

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

# Foods, gestures & toys
FOOD_TYPES = ("apple", "banana", "carrot", "sugarcane", "modak", "laddu")
FOOD_XP = {
    "sugarcane": 14,
    "modak": 15,
    "laddu": 14,
}
FOOD_MESSAGES = {
    "sugarcane": "Sweet sugarcane!",
    "modak": "Modak bliss!",
    "laddu": "Yummy laddu!",
}
GESTURE_TYPES = ("wave", "flap", "spray", "trumpet", "dance", "yawn", "bubbles", "namaskaram", "spin")
TOY_TYPES = ("ball", "peanut")
STREAK_MILESTONES = (3, 7, 14, 30)

# Outfits & unlock levels (Levels 2–10)
OUTFIT_AUTO = "auto"
OUTFIT_NONE = "none"
OUTFIT_FLOWER = "flower"
OUTFIT_SUNGLASSES = "sunglasses"
OUTFIT_BOW = "bow"
OUTFIT_SCARF = "scarf"
OUTFIT_LEAF = "leaf"
OUTFIT_NETTIPATTAM = "nettipattam"
OUTFIT_BELL = "bell"
OUTFIT_SADDLE = "saddle"
OUTFIT_LOTUS = "lotus"
OUTFIT_HALO = "halo"
OUTFIT_CAPE = "cape"
OUTFIT_CROWN = "crown"

OUTFIT_LABELS = {
    OUTFIT_AUTO: "Auto (mood & time)",
    OUTFIT_NONE: "None",
    OUTFIT_FLOWER: "Flower Crown",
    OUTFIT_SUNGLASSES: "Sunglasses",
    OUTFIT_BOW: "Ribbon Bow",
    OUTFIT_SCARF: "Cozy Scarf",
    OUTFIT_LEAF: "Sprout Leaf",
    OUTFIT_NETTIPATTAM: "Royal Nettipattam",
    OUTFIT_BELL: "Golden Temple Bell",
    OUTFIT_SADDLE: "Silk Saddle Cloth",
    OUTFIT_LOTUS: "Lotus Crown",
    OUTFIT_HALO: "Golden Halo",
    OUTFIT_CAPE: "Royal Silk Cape",
    OUTFIT_CROWN: "Temple Crown",
}
OUTFIT_UNLOCK_LEVEL = {
    OUTFIT_SCARF: 2,
    OUTFIT_LEAF: 3,
    OUTFIT_NETTIPATTAM: 4,
    OUTFIT_BELL: 5,
    OUTFIT_SADDLE: 6,
    OUTFIT_LOTUS: 7,
    OUTFIT_HALO: 8,
    OUTFIT_CAPE: 9,
    OUTFIT_CROWN: 10,
}
VALID_OUTFITS = tuple(OUTFIT_LABELS.keys())

# Dedicated sound map (all 18 .wav files in sounds/)
SOUND_FILES = {
    "walk": "walk.wav",
    "gajjelu_step": "gajjelu_step.wav",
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
    "eat": "eat.wav",
    "bubbles": "bubbles.wav",
    "yawn": "yawn.wav",
    "focus_done": "focus_done.wav",
    "dance": "dance.wav",
    "toy": "click.wav",
    "namaskaram": "gajjelu_step.wav",
    "spin": "dance.wav",
}

SOUND_COOLDOWNS = {
    "walk": 0.45,
    "gajjelu_step": 0.22,
    "click": 0.08,
    "spray": 0.6,
    "trumpet": 0.8,
    "wave": 0.5,
    "flap": 0.5,
    "reminder": 2.0,
    "eat": 0.5,
    "dance": 0.8,
    "yawn": 0.9,
    "bubbles": 0.6,
    "focus_done": 1.0,
    "toy": 0.2,
}


@dataclass(frozen=True)
class ThemePalette:
    label: str
    skin: tuple[float, float, float]
    skin_light: tuple[float, float, float]
    skin_dark: tuple[float, float, float]
    skin_deep: tuple[float, float, float]
    ear_light: tuple[float, float, float]
    ear_dark: tuple[float, float, float]
    inner_ear_light: tuple[float, float, float]
    inner_ear_base: tuple[float, float, float]
    inner_ear_dark: tuple[float, float, float]
    blush: tuple[float, float, float]
    foot_light: tuple[float, float, float]


THEMES: dict[str, ThemePalette] = {
    "classic": ThemePalette(
        label="Classic Gray",
        skin=(0.59, 0.61, 0.65),
        skin_light=(0.86, 0.88, 0.91),
        skin_dark=(0.33, 0.36, 0.40),
        skin_deep=(0.21, 0.23, 0.26),
        ear_light=(0.68, 0.70, 0.74),
        ear_dark=(0.39, 0.41, 0.46),
        inner_ear_light=(0.91, 0.76, 0.78),
        inner_ear_base=(0.82, 0.64, 0.67),
        inner_ear_dark=(0.66, 0.50, 0.53),
        blush=(0.94, 0.54, 0.56),
        foot_light=(0.69, 0.71, 0.75),
    ),
    "pink": ThemePalette(
        label="Pastel Pink",
        skin=(0.86, 0.67, 0.74),
        skin_light=(0.98, 0.89, 0.92),
        skin_dark=(0.64, 0.43, 0.52),
        skin_deep=(0.45, 0.28, 0.36),
        ear_light=(0.92, 0.75, 0.82),
        ear_dark=(0.71, 0.49, 0.58),
        inner_ear_light=(0.99, 0.88, 0.89),
        inner_ear_base=(0.95, 0.73, 0.77),
        inner_ear_dark=(0.82, 0.58, 0.63),
        blush=(0.96, 0.44, 0.54),
        foot_light=(0.90, 0.74, 0.80),
    ),
    "blue": ThemePalette(
        label="Sky Blue",
        skin=(0.56, 0.73, 0.88),
        skin_light=(0.85, 0.93, 0.99),
        skin_dark=(0.32, 0.49, 0.66),
        skin_deep=(0.20, 0.33, 0.47),
        ear_light=(0.67, 0.81, 0.93),
        ear_dark=(0.38, 0.56, 0.74),
        inner_ear_light=(0.93, 0.80, 0.85),
        inner_ear_base=(0.84, 0.68, 0.76),
        inner_ear_dark=(0.66, 0.52, 0.61),
        blush=(0.95, 0.56, 0.60),
        foot_light=(0.66, 0.80, 0.92),
    ),
    "mint": ThemePalette(
        label="Mint Fresh",
        skin=(0.54, 0.78, 0.70),
        skin_light=(0.83, 0.95, 0.90),
        skin_dark=(0.31, 0.54, 0.47),
        skin_deep=(0.19, 0.36, 0.31),
        ear_light=(0.66, 0.86, 0.78),
        ear_dark=(0.37, 0.61, 0.53),
        inner_ear_light=(0.95, 0.84, 0.80),
        inner_ear_base=(0.88, 0.72, 0.68),
        inner_ear_dark=(0.72, 0.56, 0.53),
        blush=(0.96, 0.58, 0.56),
        foot_light=(0.65, 0.85, 0.78),
    ),
    "golden": ThemePalette(
        label="Honey Gold",
        skin=(0.88, 0.75, 0.49),
        skin_light=(0.99, 0.93, 0.79),
        skin_dark=(0.65, 0.50, 0.27),
        skin_deep=(0.45, 0.33, 0.16),
        ear_light=(0.94, 0.83, 0.58),
        ear_dark=(0.72, 0.57, 0.32),
        inner_ear_light=(0.98, 0.84, 0.75),
        inner_ear_base=(0.93, 0.72, 0.60),
        inner_ear_dark=(0.78, 0.56, 0.46),
        blush=(0.94, 0.50, 0.46),
        foot_light=(0.92, 0.81, 0.57),
    ),
}
VALID_THEMES = tuple(THEMES.keys())


def get_theme(name: str) -> ThemePalette:
    return THEMES.get(name, THEMES["classic"])


TOENAIL = (0.94, 0.93, 0.89)
TUSK = (0.97, 0.96, 0.91)
EYE_DARK = (0.08, 0.09, 0.11)
MOUTH_COLOR = (0.35, 0.21, 0.24)

_CLASSIC = THEMES["classic"]
SKIN = _CLASSIC.skin
SKIN_LIGHT = _CLASSIC.skin_light
SKIN_DARK = _CLASSIC.skin_dark
SKIN_DEEP = _CLASSIC.skin_deep
EAR_LIGHT = _CLASSIC.ear_light
EAR_DARK = _CLASSIC.ear_dark
INNER_EAR_LIGHT = _CLASSIC.inner_ear_light
INNER_EAR_BASE = _CLASSIC.inner_ear_base
INNER_EAR_DARK = _CLASSIC.inner_ear_dark
BLUSH = _CLASSIC.blush

CONFETTI_COLORS = (
    (0.98, 0.34, 0.42),
    (0.99, 0.78, 0.22),
    (0.28, 0.80, 0.55),
    (0.30, 0.66, 0.98),
    (0.76, 0.46, 0.96),
)

GESTURE_ICONS = {
    "wave": "wave",
    "flap": "flap",
    "spray": "spray",
    "trumpet": "trumpet",
    "eat": "eat",
    "dance": "dance",
    "yawn": "yawn",
    "bubbles": "bubbles",
}
