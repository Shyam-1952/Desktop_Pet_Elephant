"""Comprehensive unit and headless rendering tests for Desktop Baby Elephant v3.0."""

from __future__ import annotations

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
    MOOD_EXCITED,
    MOOD_HAPPY,
    MOOD_SLEEPY,
    SOUND_DIR,
    STATE_SIT,
    STATE_SLEEP,
    STATE_STAND,
    STATE_WALK,
    VALID_OUTFITS,
    VALID_THEMES,
)
from elephant_pet.focus import FocusTimer
from elephant_pet.geometry import PetGeometry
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


class ConfigTests(unittest.TestCase):
    def test_sanitize_clamps_and_handles_invalid_values(self) -> None:
        cfg = PetConfig(
            draw_scale=99.0,
            walk_speed=-5.0,
            theme="nonexistent",
            outfit="wizard_hat",
            volume=250,
            reminder_interval_min=1,
            reminder_snooze_min=999,
            daily_water_goal=0,
            water_count_today=-3,
            sounds_enabled="yes",  # type: ignore[arg-type]
        )
        self.assertEqual(cfg.draw_scale, 3.0)
        self.assertEqual(cfg.walk_speed, 0.25)
        self.assertEqual(cfg.theme, "classic")
        self.assertEqual(cfg.outfit, "auto")
        self.assertEqual(cfg.volume, 100)
        self.assertEqual(cfg.reminder_interval_min, 5)
        self.assertEqual(cfg.reminder_snooze_min, 60)
        self.assertEqual(cfg.daily_water_goal, 1)
        self.assertEqual(cfg.water_count_today, 0)
        self.assertTrue(cfg.sounds_enabled)

    def test_save_load_roundtrip_history_and_streak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            cfg = PetConfig(
                draw_scale=2.5,
                theme="pink",
                outfit="flower",
                volume=40,
                daily_water_goal=4,
                water_count_today=5,
                water_date="2026-12-29",
                water_history={
                    "2026-12-28": 4,
                    "2026-12-27": 6,
                    "2026-12-26": 2,
                },
            )
            self.assertEqual(cfg.current_streak("2026-12-29"), 3)
            self.assertEqual(len(cfg.recent_history(7, "2026-12-29")), 7)
            self.assertTrue(save_config(cfg, path))

            loaded = load_config(path, today="2026-12-29")
            self.assertEqual(loaded.theme, "pink")
            self.assertEqual(loaded.outfit, "flower")
            self.assertEqual(loaded.water_count_today, 5)

            # Date rollover archives previous day and keeps streak ending yesterday
            rolled = load_config(path, today="2026-12-30")
            self.assertEqual(rolled.water_count_today, 0)
            self.assertEqual(rolled.water_history["2026-12-29"], 5)
            self.assertEqual(rolled.current_streak("2026-12-30"), 3)

            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{corrupt")
            self.assertEqual(load_config(path, today="2026-12-30").draw_scale, 2.0)

    def test_quiet_hours(self) -> None:
        self.assertTrue(is_in_quiet_hours(23, 22, 8))
        self.assertTrue(is_in_quiet_hours(2, 22, 8))
        self.assertFalse(is_in_quiet_hours(12, 22, 8))
        self.assertTrue(is_in_quiet_hours(14, 13, 17))
        self.assertFalse(is_in_quiet_hours(18, 13, 17))
        self.assertFalse(is_in_quiet_hours(12, 10, 10))


class GeometryAndMonitorTests(unittest.TestCase):
    def test_roundtrip_transforms_all_directions_and_scales(self) -> None:
        for scale in (1.0, 1.5, 2.0, 3.0):
            geo = PetGeometry(scale=scale)
            for direction in (-1, 1):
                for lx, ly in ((-40, 10), (0, 0), (22, -12), (38, 30)):
                    wx, wy = geo.local_to_window(lx, ly, direction)
                    rlx, rly = geo.window_to_local(wx, wy, direction)
                    self.assertAlmostEqual(lx, rlx, places=6)
                    self.assertAlmostEqual(ly, rly, places=6)

    def test_body_part_hit_testing_matches_both_directions(self) -> None:
        geo = PetGeometry(scale=2.0)
        samples = [
            (-36, 20, INTERACTION_TAIL),
            (0, 42, INTERACTION_FOOT),
            (36, 10, INTERACTION_TRUNK),
            (-12, -10, INTERACTION_EAR),
            (18, -10, INTERACTION_HEAD),
            (-10, 20, INTERACTION_BODY),
        ]
        for direction in (-1, 1):
            for lx, ly, expected in samples:
                wx, wy = geo.local_to_window(lx, ly, direction)
                self.assertEqual(geo.hit_test_part(wx, wy, direction), expected)

    def test_input_shape_mirrors_horizontally(self) -> None:
        geo = PetGeometry(scale=2.0)
        right = geo.input_shape_rects(1)
        left = geo.input_shape_rects(-1)
        for (rx, ry, rw, rh), (lx, ly, lw, lh) in zip(right, left):
            self.assertEqual((ry, rw, rh), (ly, lw, lh))
            self.assertEqual(geo.win_w - (rx + rw), lx)

    def test_multi_monitor_waypoints_and_resolve(self) -> None:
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
                return len(self.mons)

            def get_monitor(self, idx):
                return self.mons[idx]

            def get_primary_monitor(self):
                return self.mons[0]

        disp = FakeDisplay()
        all_b = resolve_bounds(disp, "all")
        self.assertEqual((all_b.x, all_b.width, all_b.height), (0, 3840, 1080))
        second = resolve_bounds(disp, "1")
        self.assertEqual((second.x, second.width), (1920, 1920))

        geo = PetGeometry(scale=2.0)
        wps = geo.compute_waypoints(second.width, second.height, screen_x=second.x, screen_y=second.y)
        self.assertGreater(wps[1][0], 1700)


class AutostartTests(unittest.TestCase):
    def test_enable_migrate_legacy_and_disable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            legacy = os.path.join(tmp, "python3.desktop")
            with open(legacy, "w", encoding="utf-8") as fh:
                fh.write("[Desktop Entry]\nExec=python3 /x/desktop_pet.py\nName=Desktop Dog\n")
            self.assertTrue(is_autostart_enabled(tmp))
            self.assertTrue(set_autostart(True, autostart_dir=tmp, script_path="/x/desktop_pet.py"))
            self.assertFalse(os.path.exists(legacy))
            self.assertTrue(is_autostart_enabled(tmp))
            self.assertTrue(set_autostart(False, autostart_dir=tmp))
            self.assertFalse(is_autostart_enabled(tmp))


class AudioTests(unittest.TestCase):
    def test_volume_conversion_and_debounce(self) -> None:
        self.assertEqual(percent_to_paplay_volume(0), 0)
        self.assertEqual(percent_to_paplay_volume(50), 32768)
        self.assertEqual(percent_to_paplay_volume(100), 65536)

        calls: list[list[str]] = []
        clock = FakeClock()
        mgr = SoundManager(sound_dir=SOUND_DIR, enabled=True, volume=60, runner=calls.append, clock=clock)
        self.assertTrue(mgr.play("click"))
        self.assertFalse(mgr.play("click"))
        clock.advance(0.2)
        self.assertTrue(mgr.play("click"))
        self.assertEqual(len(calls), 2)
        self.assertIn(f"--volume={percent_to_paplay_volume(60)}", calls[0])
        mgr.configure(enabled=False, volume=60)
        self.assertFalse(mgr.play("trumpet"))


class ReminderAndFocusTests(unittest.TestCase):
    def test_water_break_quiet_hours_and_focus(self) -> None:
        saved, notes = [], []
        clock = FakeClock(start=2000.0)
        cfg = PetConfig(
            reminder_interval_min=30,
            reminder_snooze_min=5,
            daily_water_goal=2,
            break_reminders_enabled=True,
            break_interval_min=45,
            quiet_hours_enabled=True,
            quiet_start_hour=22,
            quiet_end_hour=8,
            water_date="2026-12-29",
        )
        cur_time = [time.struct_time((2026, 12, 29, 23, 0, 0, 1, 363, 0))]
        ctrl = WaterReminderController(
            cfg,
            on_save=lambda: saved.append(cfg.water_count_today),
            clock=clock,
            localtime_fn=lambda: cur_time[0],
            today_fn=lambda: "2026-12-29",
            notifier=lambda t, b: notes.append((t, b)),
        )

        # Suppressed during quiet hours
        self.assertIsNone(ctrl.poll_due_kind(busy=False, sleeping=False))

        # Active during daytime
        cur_time[0] = time.struct_time((2026, 12, 29, 12, 30, 0, 1, 363, 0))
        self.assertIsNone(ctrl.poll_due_kind(busy=False, sleeping=False, focusing=True))
        self.assertEqual(ctrl.poll_due_kind(busy=False, sleeping=False), WaterReminderController.KIND_WATER)
        ctrl.trigger(notify=True, kind=WaterReminderController.KIND_WATER)
        self.assertEqual(ctrl.confirm_drank(), (1, 2, False))
        self.assertEqual(ctrl.confirm_drank(), (2, 2, True))
        self.assertEqual(saved, [1, 2])

        # Break reminder fires at :45
        cur_time[0] = time.struct_time((2026, 12, 29, 12, 45, 0, 1, 363, 0))
        self.assertEqual(ctrl.poll_due_kind(busy=False, sleeping=False), WaterReminderController.KIND_BREAK)
        ctrl.trigger(notify=True, kind=WaterReminderController.KIND_BREAK)
        self.assertEqual(ctrl.prompt_kind, WaterReminderController.KIND_BREAK)
        ctrl.confirm_break_done()
        self.assertFalse(ctrl.prompt_active)

        # Focus timer progression & completion
        ft = FocusTimer(clock=clock)
        ft.start(1, mode=FocusTimer.MODE_FOCUS)
        self.assertTrue(ft.is_focusing)
        clock.advance(30)
        self.assertAlmostEqual(ft.progress(), 0.5, places=2)
        self.assertEqual(ft.formatted_remaining(), "00:30")
        self.assertIsNone(ft.poll_completed())
        clock.advance(31)
        self.assertEqual(ft.poll_completed(), FocusTimer.MODE_FOCUS)
        self.assertFalse(ft.active)


class StateAndRendererTests(unittest.TestCase):
    def _make_pet(self, scale: float = 2.0, theme: str = "classic", outfit: str = "auto") -> PetState:
        cfg = PetConfig(
            draw_scale=scale,
            theme=theme,
            outfit=outfit,
            remember_position=False,
            water_date="2026-12-29",
        )
        geo = PetGeometry(scale=scale)
        reminders = WaterReminderController(
            cfg,
            today_fn=lambda: "2026-12-29",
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
            hour_fn=lambda: 12,
        )

    def test_state_toys_gestures_focus_and_smooth_turn(self) -> None:
        pet = self._make_pet()
        pet.direction = 1
        for _ in range(4):
            pet.tick()
        self.assertGreater(pet.facing_scale, -1.0)
        self.assertLessEqual(pet.facing_scale, 1.0)

        # New gestures
        self.assertTrue(pet.trigger_action("bubbles"))
        for _ in range(25):
            pet.tick()
        self.assertTrue(pet.soap_bubbles)

        self.assertTrue(pet.trigger_action("dance"))
        for _ in range(20):
            pet.tick()
        self.assertTrue(pet.notes)

        self.assertTrue(pet.trigger_action("yawn"))
        self.assertEqual(pet.mood, MOOD_SLEEPY)

        # Interactive toy toss
        self.assertTrue(pet.toss_toy("ball"))
        self.assertIsNotNone(pet.toy)
        for _ in range(15):
            pet.tick()

        # Auto outfits follow sleep / focus / goal
        pet.sleep()
        self.assertEqual(pet.active_outfit(), "nightcap")
        pet.start_focus(25)
        self.assertEqual(pet.active_outfit(), "glasses")
        pet.stop_focus()
        pet.config.water_count_today = pet.config.daily_water_goal
        self.assertEqual(pet.active_outfit(), "party")

        # Idle reaction respects recent ear interaction without IndexError
        pet.last_interaction = INTERACTION_EAR
        pet.last_interaction_ticks = 100
        for _ in range(25):
            pet.start_idle_reaction()
            self.assertNotEqual(pet.idle_reaction_type, "ear")

    def test_renderer_all_themes_outfits_gestures_and_bubbles(self) -> None:
        renderer = ElephantRenderer()
        for theme in VALID_THEMES:
            pet = self._make_pet(scale=2.0, theme=theme, outfit="auto")
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pet.geometry.win_w, pet.geometry.win_h)
            cr = cairo.Context(surf)
            for outfit in VALID_OUTFITS:
                pet.config.outfit = outfit
                cr.new_path()
                renderer.draw(cr, pet)
                non_move = [op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO]
                self.assertEqual(non_move, [], f"Leaked path in theme={theme}, outfit={outfit}")

        pet = self._make_pet(scale=2.0)
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pet.geometry.win_w, pet.geometry.win_h)
        cr = cairo.Context(surf)
        for action in GESTURE_TYPES:
            pet.state = STATE_STAND
            pet.trigger_action(action)
            for _ in range(10):
                pet.tick()
            cr.new_path()
            renderer.draw(cr, pet)
            self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])

        for toy in ("ball", "peanut"):
            pet.toss_toy(toy)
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

        # Water & break bubbles stay clamped inside window
        for kind in (WaterReminderController.KIND_WATER, WaterReminderController.KIND_BREAK):
            pet.reminders.trigger(notify=False, kind=kind)
            cr.new_path()
            renderer.draw(cr, pet)
            layout = renderer.last_reminder_layout
            assert layout is not None
            b = layout.bubble_rect
            self.assertGreaterEqual(b.x, 0)
            self.assertLessEqual(b.x + b.w, pet.geometry.win_w)
            self.assertTrue(b.contains(layout.yes_rect.x + 1, layout.yes_rect.y + 1))

        # Focus pill & confetti
        pet.reminders.dismiss()
        pet.start_focus(25)
        pet.reaction_text = None
        pet.spawn_confetti(15)
        pet.tick()
        cr.new_path()
        renderer.draw(cr, pet)
        self.assertEqual([op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO], [])


if __name__ == "__main__":
    unittest.main()
