"""Comprehensive unit and headless rendering tests for Desktop Baby Elephant v4.0."""

from __future__ import annotations

import csv
import datetime
import math
import os
import random
import tempfile
import time
import unittest

import cairo

from elephant_pet.audio import SoundManager, percent_to_paplay_volume
from elephant_pet.autostart import is_autostart_enabled, set_autostart
from elephant_pet.config import PetConfig, is_in_quiet_hours, load_config, save_config
from elephant_pet.constants import (
    FOOD_TYPES,
    GESTURE_TYPES,
    INTERACTION_BODY,
    INTERACTION_EAR,
    INTERACTION_FOOT,
    INTERACTION_HEAD,
    INTERACTION_TAIL,
    INTERACTION_TRUNK,
    MOOD_SLEEPY,
    SOUND_DIR,
    SOUND_FILES,
    STATE_SIT,
    STATE_SLEEP,
    STATE_STAND,
    STATE_WALK,
    VALID_OUTFITS,
    VALID_THEMES,
)
from elephant_pet.focus import FocusTimer
from elephant_pet.geometry import PetGeometry
from elephant_pet.instance_lock import SingleInstanceLock
from elephant_pet.monitors import resolve_bounds
from elephant_pet.reminders import WaterReminderController
from elephant_pet.renderer import ElephantRenderer
from elephant_pet.state import PetState


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class InstanceLockTests(unittest.TestCase):
    def test_single_instance_blocks_second_acquire(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "pet.lock")
            lock1 = SingleInstanceLock(path)
            lock2 = SingleInstanceLock(path)
            self.assertTrue(lock1.acquire())
            self.assertFalse(lock2.acquire())
            lock1.release()
            self.assertTrue(lock2.acquire())
            lock2.release()


class ConfigAndXPTests(unittest.TestCase):
    def test_sanitize_hotkeys_custom_messages_and_bounds(self) -> None:
        cfg = PetConfig(
            draw_scale=99.0,
            theme="bad",
            outfit="bad",
            hotkey_toggle="ctrl+alt+z",
            hotkey_log_water="F10",
            custom_water_message="  Sip some H2O!  ",
            volume=200,
        )
        self.assertEqual(cfg.draw_scale, 3.0)
        self.assertEqual(cfg.theme, "classic")
        self.assertEqual(cfg.outfit, "none")
        self.assertEqual(cfg.hotkey_toggle, "f9")
        self.assertEqual(cfg.hotkey_log_water, "f10")
        self.assertEqual(cfg.custom_water_message, "Sip some H2O!")
        self.assertEqual(cfg.volume, 100)

    def test_xp_levels_unlocks_history_summary_and_csv(self) -> None:
        cfg = PetConfig(
            daily_water_goal=4,
            water_count_today=5,
            water_date="2026-12-29",
            water_history={"2026-12-28": 4, "2026-12-27": 6, "2026-12-26": 2},
        )
        self.assertEqual(cfg.pet_level(), 1)
        self.assertFalse(cfg.is_outfit_unlocked("scarf"))
        lv, up = cfg.add_xp(80)
        self.assertTrue(up)
        self.assertGreaterEqual(lv, 2)
        self.assertTrue(cfg.is_outfit_unlocked("scarf"))

        self.assertEqual(cfg.current_streak("2026-12-29"), 3)
        summary = cfg.weekly_summary("2026-12-29")
        self.assertEqual(summary["total_cups"], 17)
        self.assertEqual(summary["days_hit_goal"], 3)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            self.assertTrue(save_config(cfg, cfg_path))
            loaded = load_config(cfg_path, today="2026-12-29")
            self.assertEqual(loaded.pet_xp, 80)

            csv_path = os.path.join(tmp, "history.csv")
            rows = cfg.export_history_csv(csv_path)
            self.assertEqual(rows, 4)
            with open(csv_path, "r", encoding="utf-8") as fh:
                parsed = list(csv.reader(fh))
            self.assertEqual(parsed[0], ["date", "cups", "goal", "met_goal"])
            self.assertEqual(parsed[-1], ["2026-12-29", "5", "4", "yes"])

    def test_quiet_hours(self) -> None:
        self.assertTrue(is_in_quiet_hours(23, 22, 8))
        self.assertTrue(is_in_quiet_hours(2, 22, 8))
        self.assertFalse(is_in_quiet_hours(12, 22, 8))
        self.assertFalse(is_in_quiet_hours(12, 10, 10))


class GeometryAndMonitorTests(unittest.TestCase):
    def test_transforms_hitboxes_and_mirroring(self) -> None:
        geo = PetGeometry(scale=2.0)
        for direction in (-1, 1):
            for lx, ly, expected in (
                (-36, 20, INTERACTION_TAIL),
                (0, 42, INTERACTION_FOOT),
                (36, 10, INTERACTION_TRUNK),
                (-12, -10, INTERACTION_EAR),
                (18, -10, INTERACTION_HEAD),
                (-10, 20, INTERACTION_BODY),
            ):
                wx, wy = geo.local_to_window(lx, ly, direction)
                self.assertEqual(geo.hit_test_part(wx, wy, direction), expected)

        right = geo.input_shape_rects(1)
        left = geo.input_shape_rects(-1)
        for (rx, ry, rw, rh), (lx, ly, lw, lh) in zip(right, left):
            self.assertEqual((ry, rw, rh), (ly, lw, lh))
            self.assertEqual(geo.win_w - (rx + rw), lx)

    def test_multi_monitor_resolve(self) -> None:
        class FakeGeo:
            def __init__(self, x, y, w, h):
                self.x, self.y, self.width, self.height = x, y, w, h

        class FakeMon:
            def __init__(self, x, y, w, h, model):
                self._g = FakeGeo(x, y, w, h)
                self._m = model

            def get_geometry(self):
                return self._g

            def get_model(self):
                return self._m

        class FakeDisplay:
            def __init__(self):
                self.mons = [FakeMon(0, 0, 1920, 1080, "A"), FakeMon(1920, 0, 1920, 1080, "B")]

            def get_n_monitors(self):
                return 2

            def get_monitor(self, idx):
                return self.mons[idx]

            def get_primary_monitor(self):
                return self.mons[0]

        all_b = resolve_bounds(FakeDisplay(), "all")
        self.assertEqual((all_b.width, all_b.height), (3840, 1080))


class AudioAndAutostartTests(unittest.TestCase):
    def test_all_dedicated_wav_files_exist(self) -> None:
        for name, filename in SOUND_FILES.items():
            path = os.path.join(SOUND_DIR, filename)
            self.assertTrue(os.path.isfile(path), f"Missing sound {name}: {path}")
            self.assertGreater(os.path.getsize(path), 1000)

    def test_volume_and_debounce(self) -> None:
        calls: list[list[str]] = []
        clock = FakeClock()
        mgr = SoundManager(sound_dir=SOUND_DIR, enabled=True, volume=60, runner=calls.append, clock=clock)
        self.assertTrue(mgr.play("eat"))
        self.assertFalse(mgr.play("eat"))
        clock.advance(0.6)
        self.assertTrue(mgr.play("focus_done"))
        self.assertIn(f"--volume={percent_to_paplay_volume(60)}", calls[0])

    def test_autostart_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            legacy = os.path.join(tmp, "python3.desktop")
            with open(legacy, "w", encoding="utf-8") as fh:
                fh.write("[Desktop Entry]\nExec=python3 /x/desktop_pet.py\nName=Desktop Dog\n")
            self.assertTrue(set_autostart(True, autostart_dir=tmp, script_path="/x/desktop_pet.py"))
            self.assertFalse(os.path.exists(legacy))
            self.assertTrue(is_autostart_enabled(tmp))
            self.assertTrue(set_autostart(False, autostart_dir=tmp))
            self.assertFalse(is_autostart_enabled(tmp))


class ReminderFocusAndStateTests(unittest.TestCase):
    def _make_pet(
        self,
        theme: str = "classic",
        outfit: str = "auto",
        hour: int = 12,
        day: datetime.date = datetime.date(2026, 6, 15),
        seasonal_outfits: bool = True,
    ) -> PetState:
        cfg = PetConfig(
            draw_scale=2.0,
            theme=theme,
            outfit=outfit,
            seasonal_outfits=seasonal_outfits,
            remember_position=False,
            water_date=day.isoformat(),
            custom_water_message="Drink H2O!",
            custom_break_message="Stand & stretch!",
        )
        geo = PetGeometry(scale=2.0)
        reminders = WaterReminderController(
            cfg,
            today_fn=lambda: day.isoformat(),
            notifier=lambda _t, _b: None,
        )
        return PetState(
            config=cfg,
            geometry=geo,
            screen_w=1920,
            screen_h=1080,
            sound=SoundManager(enabled=False),
            reminders=reminders,
            rng=random.Random(42),
            hour_fn=lambda: hour,
            date_fn=lambda: day,
        )

    def test_custom_messages_and_weekly_summary(self) -> None:
        pet = self._make_pet()
        pet.reminders.trigger(notify=False, kind=WaterReminderController.KIND_WATER)
        self.assertEqual(pet.reminders.text, "Drink H2O!")
        pet.reminders.trigger(notify=False, kind=WaterReminderController.KIND_BREAK)
        self.assertEqual(pet.reminders.text, "Stand & stretch!")
        self.assertIn("7-day total", pet.reminders.weekly_summary_text())

    def test_idle_autosleep_music_vibe_follow_mouse_and_fetch(self) -> None:
        pet = self._make_pet()
        # Music vibe
        pet.update_environment(idle_ms=1000, music_playing=True)
        self.assertTrue(pet.music_bobbing)
        # Idle auto-sleep & welcome back
        pet.update_environment(idle_ms=11 * 60_000, music_playing=False)
        self.assertEqual(pet.state, STATE_SLEEP)
        self.assertTrue(pet.auto_slept_by_idle)
        self.assertFalse(pet.music_bobbing)
        pet.update_environment(idle_ms=500, music_playing=False)
        self.assertEqual(pet.state, STATE_STAND)
        self.assertEqual(pet.reaction_text, "Welcome back!")

        # Follow mouse
        pet.set_follow_mouse(True)
        pet.set_cursor_target(200.0, 200.0)
        start_x = pet.x
        for _ in range(10):
            pet.tick()
        self.assertLess(pet.x, start_x)

        # Cross-screen fetch
        pet.start_fetch(pet.x + pet.geometry.origin_x + 40, pet.y + pet.geometry.origin_y)
        self.assertEqual(pet.state, STATE_WALK)
        for _ in range(40):
            pet.tick()
            if pet.fetch_target is None:
                break
        self.assertIsNone(pet.fetch_target)
        self.assertGreater(pet.config.pet_xp, 0)

    def test_seasonal_outfits_and_unlock_gating(self) -> None:
        dec = self._make_pet(day=datetime.date(2026, 12, 25))
        self.assertEqual(dec.active_outfit(), "none")
        octo = self._make_pet(day=datetime.date(2026, 10, 31))
        self.assertEqual(octo.active_outfit(), "none")
        locked = self._make_pet(outfit="leaf")
        self.assertEqual(locked.active_outfit(), "none")
        locked.config.add_xp(500)
        self.assertEqual(locked.active_outfit(), "leaf")

    def test_renderer_all_outfits_themes_and_night_moon(self) -> None:
        renderer = ElephantRenderer()
        pet = self._make_pet(theme="classic", outfit="auto", hour=23)
        pet.config.add_xp(1000)  # Unlock all outfits for render test
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pet.geometry.win_w, pet.geometry.win_h)
        cr = cairo.Context(surf)

        for theme in VALID_THEMES:
            pet.config.theme = theme
            for outfit in VALID_OUTFITS:
                pet.config.outfit = outfit
                cr.new_path()
                renderer.draw(cr, pet)
                self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        # Night sleeping moon & stars
        pet.sleep()
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        for action in GESTURE_TYPES:
            pet.state = STATE_STAND
            pet.trigger_action(action)
            pet.tick()
            cr.new_path()
            renderer.draw(cr, pet)
            self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        for food in FOOD_TYPES:
            pet.start_feeding(food)
            pet.tick()
            cr.new_path()
            renderer.draw(cr, pet)
            self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        # Focus pill & yawn mood
        pet.start_focus(25)
        pet.reaction_text = None
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])
        pet.trigger_action("yawn")
        self.assertEqual(pet.mood, MOOD_SLEEPY)

    def test_v5_ui_ux_margins_snap_undo_fade_ghost_and_tour(self) -> None:
        pet = self._make_pet()
        geo = pet.geometry

        # Bottom dock margin lifts Home above the dock
        wps_dock = geo.compute_waypoints(1920, 1080, margin=8, bottom_margin=52)
        wps_zero = geo.compute_waypoints(1920, 1080, margin=8, bottom_margin=0)
        self.assertEqual(wps_zero[0][1] - wps_dock[0][1], 52)

        # Magnetic edge snap
        sx, sy = geo.snap_to_screen_edges(
            wps_dock[0][0] - 10, wps_dock[0][1] - 10, 1920, 1080, edge_margin=8, bottom_margin=52
        )
        self.assertEqual((sx, sy), wps_dock[0])

        # Opacity & Ghost Mode
        pet.config.opacity = 0.8
        self.assertAlmostEqual(pet.effective_opacity(), 0.8, places=2)
        pet.ghost_mode = True
        self.assertAlmostEqual(pet.effective_opacity(), 0.45, places=2)
        pet.ghost_mode = False

        # Smooth fade out
        pet.fade_target = 0.0
        for _ in range(10):
            pet.tick()
        self.assertLess(pet.window_alpha, 0.2)
        pet.fade_target = 1.0
        for _ in range(15):
            pet.tick()
        self.assertGreater(pet.window_alpha, 0.9)

        # Water log + 4s Undo reverts both cup count and XP
        start_xp = pet.config.pet_xp
        pet.confirm_drank_water()
        self.assertEqual(pet.config.water_count_today, 1)
        self.assertGreater(pet.undo_ticks_left, 0)
        self.assertEqual(pet.undo_water_log(), (0, pet.config.daily_water_goal))
        self.assertEqual(pet.config.pet_xp, start_xp)

        # Manual day adjustment
        pet.config.set_day_cups("2026-06-14", 7)
        self.assertEqual(pet.config.water_history["2026-06-14"], 7)

        # First-run onboarding tour
        self.assertEqual(pet.onboarding_step, 0)
        self.assertFalse(pet.advance_onboarding())
        self.assertEqual(pet.onboarding_step, 1)
        self.assertFalse(pet.advance_onboarding())
        self.assertTrue(pet.advance_onboarding())
        self.assertIsNone(pet.onboarding_step)
        self.assertTrue(pet.config.onboarding_done)
        pet.replay_onboarding()
        self.assertEqual(pet.onboarding_step, 0)

        # Render quick-action bar, hover glow, status card, undo pill & tour bubble
        renderer = ElephantRenderer()
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, geo.win_w, geo.win_h)
        cr = cairo.Context(surf)

        # Tour bubble
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertIsNotNone(renderer.last_tour_layout)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        # Quick bar + hover glow + status card (when enabled and no reaction bubble is active)
        pet.config.quick_bar_enabled = True
        pet.onboarding_step = None
        pet.reaction = None
        pet.reaction_text = None
        pet.pointer_hovering = True
        pet.hover_alpha = 1.0
        pet.hovered_part = "ear"
        pet.hovered_quick_btn = "water"
        cr.new_path()
        renderer.draw(cr, pet)
        qbar = renderer.last_quick_bar_layout
        self.assertIsNotNone(qbar)
        assert qbar is not None
        self.assertEqual(len(qbar.buttons), 6)
        self.assertGreaterEqual(qbar.bar_rect.x, 0)
        self.assertLessEqual(qbar.bar_rect.x + qbar.bar_rect.w, geo.win_w)

        # Undo pill
        pet.confirm_drank_water()
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertIsNotNone(renderer.last_undo_layout)
        assert renderer.last_undo_layout is not None
        self.assertGreaterEqual(renderer.last_undo_layout.pill_rect.x, 0)

        # Ghost opacity path
        pet.ghost_mode = True
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        # v6.0: temple jewelry, contour, ambient tint, goal aura, smooth eyelid & interactive focus pill
        pet.ghost_mode = False
        pet.pointer_hovering = False
        pet.hover_alpha = 0.0
        pet.reaction = None
        pet.reaction_text = None
        pet.undo_ticks_left = 0
        pet.config.show_jewelry = True
        pet.config.water_count_today = pet.config.daily_water_goal  # triggers goal aura
        pet.eyelid_close = 0.55
        pet.start_focus(25)
        pet.reaction_text = None
        renderer.hovered_focus_pill = True
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertIsNotNone(renderer.last_focus_pill_rect)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        # Smooth eyelid eases toward 1.0 when sleeping
        pet.sleep()
        for _ in range(15):
            pet.tick()
        self.assertGreater(pet.eyelid_close, 0.9)

    def test_photo_style_renders_all_states_and_sanitizes(self) -> None:
        cfg = PetConfig(pet_style="invalid")
        self.assertEqual(cfg.pet_style, "photo")
        pet = self._make_pet(hour=23)
        pet.config.pet_style = "photo"
        pet.config.onboarding_done = True
        pet.onboarding_step = None
        renderer = ElephantRenderer()
        geo = pet.geometry
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, geo.win_w, geo.win_h)
        cr = cairo.Context(surf)

        # All core photorealistic sprites + all-sides turnaround + articulated rig + tray icon load cleanly
        for pose in ("stand", "blink", "sit", "sleep", "happy", "play", "front", "front_blink", "front_sit", "quarter", "back"):
            self.assertIsNotNone(renderer._get_photo_sprite(pose), f"Missing sprite: {pose}")
        self.assertTrue(renderer._ensure_photo_rig())
        self.assertIn("body_idle", renderer._rig_surfaces)
        self.assertIn("trunk", renderer._rig_surfaces)
        self.assertIn("eye_blink", renderer._rig_surfaces)
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(SOUND_DIR), "assets", "tray_icon.png")))

        # Verify front -> 3/4 quarter -> side pose selection & rendering across facing_angle
        pet.action = None
        pet.reaction = None
        pet.state = STATE_STAND
        pet.facing_angle = 0.0
        pet.blink = False
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "front")
        pet.blink = True
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "front_blink")
        pet.blink = False
        pet.state = STATE_SIT
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "front_sit")
        pet.state = STATE_STAND
        pet.facing_angle = 0.5
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "quarter")
        pet.facing_angle = 1.0
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "stand")
        for ang in (0.0, 0.5, 1.0):
            pet.facing_angle = ang
            cr.new_path()
            renderer.draw(cr, pet)
            self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        # Smooth walk_blend ramp up & settle down
        pet.start_walk()
        for _ in range(15):
            pet.tick()
        self.assertGreater(pet.walk_blend, 0.85)
        pet.stand()
        for _ in range(25):
            pet.tick()
        self.assertEqual(pet.walk_blend, 0.0)

        # Drag drop spawns landing dust puffs
        pet.dust_puffs.clear()
        pet.begin_drag()
        pet.end_drag()
        self.assertGreaterEqual(len(pet.dust_puffs), 3)

        # Verify lateral-sequence 4-leg kinematics: stance plants flat, swing lifts & bends knee
        ang_s, lift_s, knee_s = renderer._elephant_leg_kinematics(0.0, 0.0, 11.0, 22.0, 17.5)
        self.assertGreater(ang_s, 0.0)
        self.assertEqual(lift_s, 0.0)
        self.assertEqual(knee_s, 0.0)
        ang_w, lift_w, knee_w = renderer._elephant_leg_kinematics(math.pi * 1.6, 0.0, 11.0, 22.0, 17.5)
        self.assertLess(lift_w, -10.0)
        self.assertLess(knee_w, -8.0)

        # Render articulated walk cycle across full stride (left & right + blinking mid-step + per-foot shadows)
        pet.state = STATE_WALK
        pet.walk_blend = 1.0
        for phase in (0.0, 1.57, 3.14, 4.71):
            pet.leg_phase = phase
            for direction in (-1, 1):
                pet.direction = direction
                pet.facing_scale = float(direction)
                pet.blink = phase == 3.14
                cr.new_path()
                renderer.draw(cr, pet)
                self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])
        pet.blink = False

        # Idle articulated rig renders cleanly with live trunk sway & focus halo
        pet.stand()
        pet.walk_blend = 0.0
        pet.start_focus(25)
        pet.state = STATE_STAND
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])
        pet.stop_focus()

        # Verify side-angle fallback pose selection (sit, sleep, happy, play, eat, blink)
        pet.reaction = None
        pet.reaction_text = None
        pet.facing_angle = 1.0
        pet.state = STATE_STAND
        pet.blink = True
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "blink")
        pet.blink = False
        pet.state = STATE_SIT
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "sit")
        pet.state = STATE_SLEEP
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "sleep")
        pet.wake_up()
        pet.trigger_action("trumpet")
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "happy")
        pet.toss_toy("ball")
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "play")
        pet.start_feeding("apple")
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "play")
        pet.food_ticks_left = 20
        self.assertEqual(renderer._pick_photo_sprite(pet)[1], "happy")
        pet.food_type = None
        pet.action = None

        for state_name in (STATE_STAND, STATE_WALK, STATE_SIT, STATE_SLEEP):
            pet.state = state_name
            for direction in (-1, 1):
                pet.direction = direction
                pet.facing_scale = float(direction)
                cr.new_path()
                renderer.draw(cr, pet)
                self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        for action_name in ("dance", "spray", "bubbles", "trumpet", "yawn"):
            pet.state = STATE_STAND
            pet.trigger_action(action_name)
            for _ in range(12):
                pet.tick()
            cr.new_path()
            renderer.draw(cr, pet)
            self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        pet.state = STATE_STAND
        pet.toss_toy("ball")
        for _ in range(15):
            pet.tick()
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

    def test_temple_charm_patrol_pause_petals_stretch_and_chimes(self) -> None:
        played: list[list[str]] = []
        cfg = PetConfig(pet_style="photo", draw_scale=2.0, onboarding_done=True)
        geo = PetGeometry(scale=2.0)
        sound = SoundManager(sound_dir=SOUND_DIR, enabled=True, volume=70, runner=played.append, clock=FakeClock())
        pet = PetState(cfg, geo, 1920, 1080, sound=sound, rng=random.Random(3))
        pet.onboarding_step = None

        # 1. Corner patrol pause stops briefly, then resumes to next corner
        pet.start_walk()
        pet.x, pet.y = pet.walk_waypoints[pet.walk_index]
        old_idx = pet.walk_index
        pet.tick()
        self.assertEqual(pet.state, STATE_STAND)
        self.assertGreater(pet.patrol_pause_ticks, 0)
        pet.patrol_pause_ticks = 1
        pet.tick()
        self.assertEqual(pet.state, STATE_WALK)
        self.assertEqual(pet.walk_index, (old_idx + 1) % len(pet.walk_waypoints))

        # 2. Wake-up stretch + happy gajjelu chime
        pet.sleep()
        pet.wake_up()
        self.assertGreater(pet.wake_stretch_ticks, 0)
        pet.start_reaction("happy", "Yay!")
        self.assertTrue(any("gajjelu_step.wav" in cmd[-1] for cmd in played))

        # 3. Marigold & jasmine petals drift and render cleanly
        pet.spawn_petals(18)
        self.assertEqual(len(pet.petals), 18)
        y0 = float(pet.petals[0]["y"])
        pet.tick()
        self.assertGreater(float(pet.petals[0]["y"]), y0)

        renderer = ElephantRenderer()
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, geo.win_w, geo.win_h)
        cr = cairo.Context(surf)
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        # 4. Double-blink schedules quick second blink
        pet.reaction = None
        pet.reaction_text = None
        pet.wake_stretch_ticks = 0
        pet.blink = True
        pet.blink_ticks = 1
        pet._pending_double_blink = True
        pet.tick()
        self.assertFalse(pet.blink)
        self.assertEqual(pet.next_blink_ticks, 5)

    def test_reminder_pauses_and_resumes_walking(self) -> None:
        pet = self._make_pet()
        # 1. Active patrol walk -> water reminder pauses -> Drank resumes walking
        pet.start_walk()
        self.assertEqual(pet.state, STATE_WALK)
        pet.start_water_reminder(notify=False)
        self.assertEqual(pet.state, STATE_STAND)
        pet.confirm_reminder()
        self.assertEqual(pet.state, STATE_WALK)
        self.assertTrue(pet.auto_walking)

        # 2. Active patrol walk -> water reminder pauses -> Later (snooze) resumes walking
        pet.start_water_reminder(notify=False)
        self.assertEqual(pet.state, STATE_STAND)
        pet.snooze_water_reminder()
        self.assertEqual(pet.state, STATE_WALK)
        self.assertTrue(pet.auto_walking)

        # 3. Break reminder -> Done resumes walking
        pet._pause_walk_for_reminder()
        pet.reminders.trigger(notify=False, kind=WaterReminderController.KIND_BREAK)
        self.assertEqual(pet.state, STATE_STAND)
        pet.confirm_reminder()
        self.assertEqual(pet.state, STATE_WALK)
        self.assertTrue(pet.auto_walking)

        # 4. Reminder timeout resumes walking automatically
        pet.start_water_reminder(notify=False)
        pet.reminders.prompt_ticks_left = 1
        pet.tick()
        self.assertEqual(pet.state, STATE_WALK)

        # 5. Sitting (not walking) -> reminder -> Drank stays sitting
        pet.sit()
        pet.start_water_reminder(notify=False)
        self.assertEqual(pet.state, STATE_SIT)
        pet.confirm_reminder()
        self.assertEqual(pet.state, STATE_SIT)

        # 6. Multi-angle facing_angle turns to side (1.0) while walking, back to front (0.0) when standing/reminding
        pet.onboarding_step = None
        pet.start_walk()
        for _ in range(25):
            pet.tick()
        self.assertGreater(pet.facing_angle, 0.9)
        pet.start_water_reminder(notify=False)
        for _ in range(25):
            pet.tick()
        self.assertLess(pet.facing_angle, 0.1)


if __name__ == "__main__":
    unittest.main()
