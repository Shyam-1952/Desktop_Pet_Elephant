"""Comprehensive unit and headless rendering tests for Desktop Baby Elephant."""

from __future__ import annotations

import os
import random
import tempfile
import time
import unittest

import cairo

from elephant_pet.audio import SoundManager, percent_to_paplay_volume
from elephant_pet.config import PetConfig, load_config, save_config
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
)
from elephant_pet.geometry import PetGeometry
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
            volume=250,
            reminder_interval_min=1,
            reminder_snooze_min=999,
            daily_water_goal=0,
            water_count_today=-3,
            sounds_enabled="yes",  # type: ignore[arg-type]
        )
        self.assertEqual(cfg.draw_scale, 3.0)
        self.assertEqual(cfg.walk_speed, 0.25)
        self.assertEqual(cfg.volume, 100)
        self.assertEqual(cfg.reminder_interval_min, 5)
        self.assertEqual(cfg.reminder_snooze_min, 60)
        self.assertEqual(cfg.daily_water_goal, 1)
        self.assertEqual(cfg.water_count_today, 0)
        self.assertTrue(cfg.sounds_enabled)

    def test_save_load_roundtrip_and_corrupt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            cfg = PetConfig(draw_scale=2.5, volume=40, water_count_today=3, water_date="2026-12-29")
            self.assertTrue(save_config(cfg, path))

            loaded = load_config(path, today="2026-12-29")
            self.assertEqual(loaded.draw_scale, 2.5)
            self.assertEqual(loaded.volume, 40)
            self.assertEqual(loaded.water_count_today, 3)

            # Date rollover resets today's count
            rolled = load_config(path, today="2026-12-30")
            self.assertEqual(rolled.water_count_today, 0)
            self.assertEqual(rolled.water_date, "2026-12-30")

            # Corrupt file falls back cleanly to defaults
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not valid json")
            recovered = load_config(path, today="2026-12-30")
            self.assertEqual(recovered.draw_scale, 2.0)


class GeometryTests(unittest.TestCase):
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
        self.assertEqual(len(right), len(left))
        for (rx, ry, rw, rh), (lx, ly, lw, lh) in zip(right, left):
            self.assertEqual(ry, ly)
            self.assertEqual(rw, lw)
            self.assertEqual(rh, lh)
            self.assertEqual(geo.win_w - (rx + rw), lx)

    def test_waypoints_and_clamp(self) -> None:
        geo = PetGeometry(scale=2.0)
        wps = geo.compute_waypoints(1920, 1080)
        self.assertEqual(len(wps), 4)
        self.assertGreater(wps[0][0], wps[1][0])
        self.assertGreater(wps[0][1], wps[3][1])
        cx, cy = geo.clamp_to_screen(-9999, 9999, 1920, 1080)
        self.assertGreater(cx, -200)
        self.assertLess(cy, 1080)


class AudioTests(unittest.TestCase):
    def test_volume_conversion_and_debounce(self) -> None:
        self.assertEqual(percent_to_paplay_volume(0), 0)
        self.assertEqual(percent_to_paplay_volume(50), 32768)
        self.assertEqual(percent_to_paplay_volume(100), 65536)

        calls: list[list[str]] = []
        clock = FakeClock()
        mgr = SoundManager(sound_dir=SOUND_DIR, enabled=True, volume=60, runner=calls.append, clock=clock)
        self.assertTrue(mgr.play("click"))
        self.assertFalse(mgr.play("click"))  # debounced
        clock.advance(0.2)
        self.assertTrue(mgr.play("click"))
        self.assertEqual(len(calls), 2)
        self.assertIn(f"--volume={percent_to_paplay_volume(60)}", calls[0])

        mgr.configure(enabled=False, volume=60)
        self.assertFalse(mgr.play("trumpet"))
        mgr.configure(enabled=True, volume=0)
        self.assertFalse(mgr.play("trumpet"))
        self.assertFalse(mgr.play("nonexistent_sound"))


class ReminderTests(unittest.TestCase):
    def test_schedule_snooze_sleep_and_hydration_goal(self) -> None:
        saved = []
        notes = []
        clock = FakeClock(start=2000.0)
        cfg = PetConfig(reminder_interval_min=30, reminder_snooze_min=5, daily_water_goal=2, water_date="2026-12-29")
        fake_time = time.struct_time((2026, 12, 29, 12, 30, 0, 1, 363, 0))
        ctrl = WaterReminderController(
            cfg,
            on_save=lambda: saved.append(cfg.water_count_today),
            clock=clock,
            localtime_fn=lambda: fake_time,
            today_fn=lambda: "2026-12-29",
            notifier=lambda t, b: notes.append((t, b)),
        )

        self.assertFalse(ctrl.should_trigger(busy=False, sleeping=True))
        self.assertFalse(ctrl.should_trigger(busy=True, sleeping=False))
        self.assertTrue(ctrl.should_trigger(busy=False, sleeping=False))
        self.assertFalse(ctrl.should_trigger(busy=False, sleeping=False))  # same slot

        ctrl.trigger(notify=True)
        self.assertTrue(ctrl.prompt_active)
        self.assertEqual(len(notes), 1)

        # Snooze delays next trigger
        self.assertEqual(ctrl.snooze(), 5)
        self.assertFalse(ctrl.prompt_active)
        self.assertFalse(ctrl.should_trigger(busy=False, sleeping=False))
        clock.advance(5 * 60 + 1)
        self.assertTrue(ctrl.should_trigger(busy=False, sleeping=False))

        # Drinking cups tracks progress and hits goal
        self.assertEqual(ctrl.confirm_drank(), (1, 2, False))
        self.assertEqual(ctrl.confirm_drank(), (2, 2, True))
        self.assertEqual(saved, [1, 2])
        self.assertEqual(ctrl.progress_label(), "2 / 2 cups today")

        # Pause suppresses triggers
        ctrl.paused = True
        ctrl.snooze_until = 1.0
        self.assertFalse(ctrl.should_trigger(busy=False, sleeping=False))


class StateAndRendererTests(unittest.TestCase):
    def _make_pet(self, scale: float = 2.0) -> PetState:
        cfg = PetConfig(draw_scale=scale, remember_position=False, water_date="2026-12-29")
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

    def test_state_lifecycle_feeding_and_reactions(self) -> None:
        pet = self._make_pet()
        self.assertEqual(pet.state, STATE_STAND)

        # Walk and go home
        pet.start_walk()
        self.assertEqual(pet.state, STATE_WALK)
        for _ in range(10):
            self.assertTrue(pet.tick())
        pet.go_home()
        for _ in range(40):
            pet.tick()
            if pet.state == STATE_STAND:
                break
        self.assertEqual(pet.state, STATE_STAND)

        # Feeding completes with happy reaction & sparkles
        self.assertTrue(pet.start_feeding("apple"))
        for _ in range(90):
            pet.tick()
        self.assertEqual(pet.reaction, "happy")
        self.assertEqual(pet.mood, MOOD_HAPPY)
        self.assertTrue(pet.sparkles or pet.hearts)

        # Sleep ignores feeding and clears actions
        pet.sleep()
        self.assertEqual(pet.state, STATE_SLEEP)
        self.assertEqual(pet.mood, MOOD_SLEEPY)
        self.assertFalse(pet.start_feeding("banana"))

        # Confirming water wakes via manual reminder & increments count
        pet.start_water_reminder(notify=False)
        self.assertEqual(pet.state, STATE_STAND)
        self.assertTrue(pet.reminders.prompt_active)
        count, _, _ = pet.confirm_drank_water()
        self.assertEqual(count, 1)
        self.assertFalse(pet.reminders.prompt_active)

        # Double-click surprise
        pet.trigger_double_click()
        self.assertEqual(pet.reaction, "surprise")
        self.assertEqual(pet.mood, MOOD_EXCITED)

        # Idle reaction respects recent ear interaction
        pet.last_interaction = INTERACTION_EAR
        pet.last_interaction_ticks = 100
        for _ in range(25):
            pet.start_idle_reaction()
            self.assertNotEqual(pet.idle_reaction_type, "ear")

    def test_update_geometry_rescales_cleanly(self) -> None:
        pet = self._make_pet(scale=2.0)
        pet.update_geometry(PetGeometry(scale=1.5), 1920, 1080)
        self.assertEqual(pet.geometry.scale, 1.5)
        self.assertEqual(pet.geometry.win_w, 210)
        self.assertEqual(pet.geometry.win_h, 192)

    def test_renderer_zero_leaked_paths_and_clamped_bubbles(self) -> None:
        renderer = ElephantRenderer()
        for scale in (1.0, 2.0, 3.0):
            pet = self._make_pet(scale=scale)
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pet.geometry.win_w, pet.geometry.win_h)
            cr = cairo.Context(surf)

            # All states & directions
            for direction in (-1, 1):
                pet.direction = direction
                for st in (STATE_STAND, STATE_WALK, STATE_SIT, STATE_SLEEP):
                    pet.state = st
                    pet.action = None
                    pet.reaction = None
                    pet.reaction_text = None
                    pet.reminders.dismiss()
                    cr.new_path()
                    renderer.draw(cr, pet)
                    non_move = [op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO]
                    self.assertEqual(non_move, [], f"Leaked path in {st}, dir={direction}, scale={scale}")

            # All gestures & foods
            pet.state = STATE_STAND
            for action in GESTURE_TYPES:
                pet.action = action
                pet.tick()
                cr.new_path()
                renderer.draw(cr, pet)
                non_move = [op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO]
                self.assertEqual(non_move, [], f"Leaked path in action={action}")

            for food in FOOD_TYPES:
                pet.start_feeding(food)
                cr.new_path()
                renderer.draw(cr, pet)
                non_move = [op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO]
                self.assertEqual(non_move, [], f"Leaked path in food={food}")

            # All reactions + long speech bubble
            for reaction in (
                "happy", "surprise", "head_tickled", "ear_tickled",
                "trunk_tickled", "body_tickled", "tail_tickled", "foot_tapped",
            ):
                pet.action = None
                pet.start_reaction(reaction, "Yay! Time to stay hydrated!")
                cr.new_path()
                renderer.draw(cr, pet)
                non_move = [op for op in cr.copy_path() if op[0] != cairo.PATH_MOVE_TO]
                self.assertEqual(non_move, [], f"Leaked path in reaction={reaction}")

            # Inline reminder bubble layout stays within window bounds
            pet.reaction = None
            pet.reaction_text = None
            pet.reminders.trigger(notify=False)
            cr.new_path()
            renderer.draw(cr, pet)
            layout = renderer.last_reminder_layout
            self.assertIsNotNone(layout)
            assert layout is not None
            b = layout.bubble_rect
            self.assertGreaterEqual(b.x, 0)
            self.assertGreaterEqual(b.y, 0)
            self.assertLessEqual(b.x + b.w, pet.geometry.win_w)
            self.assertLessEqual(b.y + b.h, pet.geometry.win_h)
            self.assertTrue(b.contains(layout.yes_rect.x + 1, layout.yes_rect.y + 1))
            self.assertTrue(b.contains(layout.snooze_rect.x + 1, layout.snooze_rect.y + 1))


if __name__ == "__main__":
    unittest.main()
