"""GTK3 + X11/Wayland window shell for the Desktop Baby Elephant v4.0 pet."""

from __future__ import annotations

import math
import os
import random
import signal
import threading
from typing import Optional

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from .audio import SoundManager
from .config import PetConfig, load_config, save_config
from .constants import (
    AUTO_HIDE_MS,
    MANUAL_HIDE_SAFETY_MS,
    TICK_MS,
)
from .fetch import FetchBallWindow
from .focus import FocusTimer
from .geometry import PetGeometry, Rect
from .idle_media import EnvironmentMonitor
from .instance_lock import SingleInstanceLock
from .monitors import list_monitors, resolve_bounds
from .preferences import PreferencesDialog
from .reminders import WaterReminderController
from .renderer import ElephantRenderer
from .state import PetState
from .tray import TrayIndicator
from .wayland import configure_layer_shell

try:
    from pynput import keyboard as pynput_keyboard

    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False


class DesktopPet(Gtk.Window):
    """Frameless, click-through, override-redirect desktop elephant window."""

    def __init__(self, config_path: Optional[str] = None) -> None:
        self._is_wayland = os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        self._using_layer_shell = False

        win_type = Gtk.WindowType.TOPLEVEL if self._is_wayland else Gtk.WindowType.POPUP
        super().__init__(type=win_type)

        if self._is_wayland:
            self._using_layer_shell = configure_layer_shell(self)
            if not self._using_layer_shell:
                print(
                    "Note: Wayland session detected without gtk-layer-shell. "
                    "For best overlay behavior, run on X11 or install gir1.2-gtklayershell-0.1."
                )

        self._config_path = config_path
        self.config: PetConfig = load_config(config_path)
        self.geometry = PetGeometry(scale=self.config.draw_scale)
        self.sound = SoundManager(enabled=self.config.sounds_enabled, volume=self.config.volume)
        self.reminders = WaterReminderController(self.config, on_save=self._save_config)
        self.focus = FocusTimer()
        self.renderer = ElephantRenderer()

        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_can_focus(False)
        self.set_default_size(self.geometry.win_w, self.geometry.win_h)
        self.set_size_request(self.geometry.win_w, self.geometry.win_h)
        self.set_app_paintable(True)
        self.set_resizable(False)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual and screen.is_composited():
            self.set_visual(visual)
        else:
            print("Warning: no compositor detected; background may not be transparent.")

        self._display = screen.get_display()
        bounds = resolve_bounds(self._display, self.config.monitor_mode)
        self.screen_x = bounds.x
        self.screen_y = bounds.y
        self.screen_w = bounds.width
        self.screen_h = bounds.height

        self.pet = PetState(
            config=self.config,
            geometry=self.geometry,
            screen_w=self.screen_w,
            screen_h=self.screen_h,
            screen_x=self.screen_x,
            screen_y=self.screen_y,
            sound=self.sound,
            reminders=self.reminders,
            focus=self.focus,
        )

        # Pointer & cursor state
        self._mouse_pressed = False
        self._mouse_down_x = 0.0
        self._mouse_down_y = 0.0
        self._drag_offset = (0.0, 0.0)
        self._skip_next_release = False
        self._last_input_key: Optional[tuple] = None
        self._last_cursor_name: Optional[str] = None
        self._prefs_dialog: Optional[PreferencesDialog] = None
        self._kb_listener = None
        self._tick_source_id: Optional[int] = None

        # Cross-screen fetch state
        self._fetch_win: Optional[FetchBallWindow] = None
        self._fetch_ball: Optional[dict[str, float]] = None

        # Environment monitor (desktop idle, MPRIS music, battery & fullscreen)
        self._hidden_by_fullscreen = False
        self._env = EnvironmentMonitor(interval_sec=5.0)
        self._env.check_idle = self.config.auto_sleep_enabled
        self._env.check_music = self.config.music_vibe_enabled
        self._env.check_battery = self.config.battery_awareness_enabled
        self._env.check_fullscreen = self.config.auto_hide_on_fullscreen
        self._env.start()

        self.connect("draw", self.on_draw)
        self.connect("destroy", self._on_destroy)
        self.connect("button-press-event", self.on_button_press)
        self.connect("button-release-event", self.on_button_release)
        self.connect("motion-notify-event", self.on_motion)
        self.connect("leave-notify-event", self.on_leave)
        self.connect("map-event", self.on_map)

        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )

        if not self._using_layer_shell:
            self.move(int(self.pet.x), int(self.pet.y))

        self.tray = TrayIndicator(
            on_toggle_visible=self.toggle_hidden,
            on_log_water=self._log_water_and_refresh,
            on_toggle_focus=self._toggle_quick_focus,
            on_toggle_mute=lambda: self._toggle_mute(None),
            on_open_prefs=self._open_preferences,
            on_quit=self._quit,
        )

        self._build_menu()
        self._start_hotkey_listener()
        self._screen = screen
        self._screen_sig_ids = [
            screen.connect("size-changed", lambda _s: self._sync_monitor_bounds()),
            screen.connect("monitors-changed", lambda _s: self._sync_monitor_bounds()),
        ]
        self.reminders.send_weekly_summary(force=False)
        GLib.timeout_add(900, lambda: (self.pet.greet_on_start(), False)[1])
        self._tick_source_id = GLib.timeout_add(TICK_MS, self.tick)

    def _sync_monitor_bounds(self) -> None:
        """Keep the pet anchored to the right corner/edge when resolution or scaling changes."""
        bounds = resolve_bounds(self._display, self.config.monitor_mode)
        if (bounds.x, bounds.y, bounds.width, bounds.height) == (
            self.screen_x,
            self.screen_y,
            self.screen_w,
            self.screen_h,
        ):
            return
        self.screen_x = bounds.x
        self.screen_y = bounds.y
        self.screen_w = bounds.width
        self.screen_h = bounds.height
        self.pet.update_geometry(
            self.geometry, self.screen_w, self.screen_h, self.screen_x, self.screen_y
        )
        if not self._using_layer_shell:
            self.move(int(self.pet.x), int(self.pet.y))
        self.update_input_shape(force=True)
        self.queue_draw()

    def _disconnect_screen_signals(self) -> None:
        for sig_id in getattr(self, "_screen_sig_ids", ()):
            try:
                self._screen.disconnect(sig_id)
            except Exception:
                pass
        self._screen_sig_ids = []

    # ------------------------------------------------------------------
    # Config & live updates
    # ------------------------------------------------------------------
    def _save_config(self) -> None:
        save_config(self.config, self._config_path)

    def _apply_preferences(self, updated: PetConfig) -> None:
        scale_changed = abs(updated.draw_scale - self.config.draw_scale) > 1e-4
        monitor_changed = updated.monitor_mode != self.config.monitor_mode

        for field_name in (
            "pet_style",
            "theme",
            "outfit",
            "seasonal_outfits",
            "show_tilakam",
            "show_jewelry",
            "draw_scale",
            "walk_speed",
            "auto_sleep_enabled",
            "auto_sleep_min",
            "music_vibe_enabled",
            "auto_hide_on_fullscreen",
            "battery_awareness_enabled",
            "remember_position",
            "auto_hide_on_printscreen",
            "hotkey_toggle",
            "hotkey_log_water",
            "hotkey_focus",
            "hotkey_toss_ball",
            "hotkey_ghost",
            "opacity",
            "bottom_margin",
            "edge_margin",
            "snap_to_edges",
            "quick_bar_enabled",
            "sounds_enabled",
            "volume",
            "monitor_mode",
            "reminders_enabled",
            "reminder_interval_min",
            "reminder_snooze_min",
            "daily_water_goal",
            "cup_size_ml",
            "water_schedule_enabled",
            "water_start_time",
            "water_end_time",
            "lunch_break_enabled",
            "lunch_start_time",
            "lunch_end_time",
            "post_focus_water_nudge",
            "custom_water_message",
            "break_reminders_enabled",
            "break_interval_min",
            "custom_break_message",
            "quiet_hours_enabled",
            "quiet_start_hour",
            "quiet_end_hour",
        ):
            setattr(self.config, field_name, getattr(updated, field_name))
        self.config.sanitize()

        self._env.check_idle = self.config.auto_sleep_enabled
        self._env.check_music = self.config.music_vibe_enabled
        self._env.check_battery = self.config.battery_awareness_enabled
        self._env.check_fullscreen = self.config.auto_hide_on_fullscreen
        if not self.config.auto_hide_on_fullscreen and self._hidden_by_fullscreen:
            self._hidden_by_fullscreen = False
            self._reveal()
        self.sound.configure(self.config.sounds_enabled, self.config.volume)
        if scale_changed or monitor_changed:
            bounds = resolve_bounds(self._display, self.config.monitor_mode)
            self.screen_x = bounds.x
            self.screen_y = bounds.y
            self.screen_w = bounds.width
            self.screen_h = bounds.height
            self.geometry = PetGeometry(scale=self.config.draw_scale)
            self.set_size_request(self.geometry.win_w, self.geometry.win_h)
            self.resize(self.geometry.win_w, self.geometry.win_h)
            self.pet.update_geometry(
                self.geometry, self.screen_w, self.screen_h, self.screen_x, self.screen_y
            )
            if not self._using_layer_shell:
                self.move(int(self.pet.x), int(self.pet.y))
            self.update_input_shape(force=True)
        else:
            self.pet.refresh_margins()
            if not self._using_layer_shell:
                self.move(int(self.pet.x), int(self.pet.y))

        self._refresh_menu_labels()
        self._save_config()
        self.queue_draw()

    def _open_preferences(self) -> None:
        if self._prefs_dialog is not None:
            self._prefs_dialog.present()
            return

        self._prefs_dialog = PreferencesDialog(
            config=self.config,
            monitors=list_monitors(self._display),
            on_apply=self._apply_preferences,
            on_reset_water=lambda: (self.reminders.reset_today(), self._refresh_menu_labels()),
            on_adjust_water_day=self._adjust_water_day,
            on_weekly_summary=self._trigger_weekly_summary,
            on_replay_tips=self._replay_onboarding,
            on_reset_home=self._go_home_and_save,
            on_close=lambda: setattr(self, "_prefs_dialog", None),
        )
        self._prefs_dialog.show_all()

    def _adjust_water_day(self, date_str: str, cups: int) -> None:
        self.config.set_day_cups(date_str, cups)
        self._save_config()
        self._refresh_menu_labels()

    def _replay_onboarding(self) -> None:
        self.pet.replay_onboarding()
        self._save_config()
        self.update_input_shape(force=True)

    def _trigger_weekly_summary(self) -> str:
        self.reminders.send_weekly_summary(force=True)
        return self.reminders.weekly_summary_text()

    # ------------------------------------------------------------------
    # Context menu
    # ------------------------------------------------------------------
    def _build_submenu(self, label: str, items: list[tuple[str, object]]) -> Gtk.MenuItem:
        root = Gtk.MenuItem(label=label)
        sub = Gtk.Menu()
        for item_label, handler in items:
            mi = Gtk.MenuItem(label=item_label)
            mi.connect("activate", handler)
            sub.append(mi)
        root.set_submenu(sub)
        return root

    def _build_menu(self) -> None:
        self.menu = Gtk.Menu()

        for label, handler in (
            ("Walk", lambda _w: self.pet.start_walk()),
            ("Stand", lambda _w: self.pet.stand()),
            ("Sit", lambda _w: self.pet.sit()),
            ("Sleep", lambda _w: self.pet.sleep()),
            ("Wake Up", lambda _w: self.pet.wake_up()),
            ("Go Home", lambda _w: self._go_home_and_save()),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", handler)
            self.menu.append(item)

        self._follow_item = Gtk.MenuItem(label="")
        self._follow_item.connect("activate", self._toggle_follow_mouse)
        self.menu.append(self._follow_item)

        self.menu.append(Gtk.SeparatorMenuItem())

        self.menu.append(
            self._build_submenu(
                "Feed",
                [
                    ("Apple", lambda _w: self.pet.start_feeding("apple")),
                    ("Banana", lambda _w: self.pet.start_feeding("banana")),
                    ("Carrot", lambda _w: self.pet.start_feeding("carrot")),
                    ("Sugarcane", lambda _w: self.pet.start_feeding("sugarcane")),
                    ("Modak", lambda _w: self.pet.start_feeding("modak")),
                    ("Laddu", lambda _w: self.pet.start_feeding("laddu")),
                ],
            )
        )
        self.menu.append(
            self._build_submenu(
                "Play & Gestures",
                [
                    ("Namaskaram!", lambda _w: self.pet.trigger_action("namaskaram")),
                    ("Spin!", lambda _w: self.pet.trigger_action("spin")),
                    ("20-20-20 Eye Break", lambda _w: self.pet.start_eye_break(20)),
                    ("Cross-Screen Fetch!", lambda _w: self.start_cross_screen_fetch()),
                    ("Toss Ball (here)", lambda _w: self.pet.toss_toy("ball")),
                    ("Toss Peanut", lambda _w: self.pet.toss_toy("peanut")),
                    ("Dance!", lambda _w: self.pet.trigger_action("dance")),
                    ("Blow Bubbles", lambda _w: self.pet.trigger_action("bubbles")),
                    ("Wave Trunk", lambda _w: self.pet.trigger_action("wave")),
                    ("Flap Ears", lambda _w: self.pet.trigger_action("flap")),
                    ("Spray Water", lambda _w: self.pet.trigger_action("spray")),
                    ("Trumpet!", lambda _w: self.pet.trigger_action("trumpet")),
                    ("Yawn & Stretch", lambda _w: self.pet.trigger_action("yawn")),
                ],
            )
        )
        self.menu.append(
            self._build_submenu(
                "Focus Timer",
                [
                    ("Focus 25 min", lambda _w: self.pet.start_focus(25, FocusTimer.MODE_FOCUS)),
                    ("Focus 50 min", lambda _w: self.pet.start_focus(50, FocusTimer.MODE_FOCUS)),
                    ("Short Break (5 min)", lambda _w: self.pet.start_focus(5, FocusTimer.MODE_BREAK)),
                    ("Stop Timer", lambda _w: self.pet.stop_focus()),
                ],
            )
        )

        self.menu.append(Gtk.SeparatorMenuItem())

        self._water_status_item = Gtk.MenuItem(label="")
        self._water_status_item.connect("activate", lambda _w: self._log_water_and_refresh())
        self.menu.append(self._water_status_item)

        remind_item = Gtk.MenuItem(label="Remind me now")
        remind_item.connect("activate", lambda _w: self.pet.start_water_reminder(notify=True))
        self.menu.append(remind_item)

        self._pause_reminders_item = Gtk.MenuItem(label="")
        self._pause_reminders_item.connect("activate", self._toggle_pause_reminders)
        self.menu.append(self._pause_reminders_item)

        self._mute_item = Gtk.MenuItem(label="")
        self._mute_item.connect("activate", self._toggle_mute)
        self.menu.append(self._mute_item)

        self._ghost_item = Gtk.MenuItem(label="")
        self._ghost_item.connect("activate", lambda _w: self.toggle_ghost_mode())
        self.menu.append(self._ghost_item)

        self.menu.append(Gtk.SeparatorMenuItem())

        prefs_item = Gtk.MenuItem(label="Preferences\u2026")
        prefs_item.connect("activate", lambda _w: self._open_preferences())
        self.menu.append(prefs_item)

        hide_item = Gtk.MenuItem(label="Hide (for screenshot)")
        hide_item.connect("activate", lambda _w: self.manual_hide(MANUAL_HIDE_SAFETY_MS))
        self.menu.append(hide_item)

        self.menu.append(Gtk.SeparatorMenuItem())

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", lambda _w: self._quit())
        self.menu.append(quit_item)

        self._refresh_menu_labels()
        self.menu.show_all()

    def _refresh_menu_labels(self) -> None:
        water_lbl = self.reminders.progress_label()
        lv = self.config.pet_level()
        self._water_status_item.set_label(f"Log Water Cup ({water_lbl} · Lv.{lv})")
        self._follow_item.set_label(
            "Stop Following Mouse" if self.pet.follow_mouse else "Follow Mouse"
        )
        self._pause_reminders_item.set_label(
            "Resume Reminders" if self.reminders.paused else "Pause Reminders"
        )
        self._mute_item.set_label(
            "Unmute Sounds" if not self.config.sounds_enabled else "Mute Sounds"
        )
        self._ghost_item.set_label(
            "Exit Ghost Mode" if self.pet.ghost_mode else "Ghost Mode (click-through)"
        )
        self.tray.update(
            visible=self.get_visible(),
            water_label=water_lbl,
            muted=not self.config.sounds_enabled,
            focusing=self.focus.is_focusing,
            focus_label=self.focus.formatted_remaining(),
        )

    def _log_water_and_refresh(self) -> None:
        self.pet.confirm_drank_water()
        self._save_config()
        self._refresh_menu_labels()

    def _toggle_quick_focus(self) -> None:
        if self.focus.active:
            self.pet.stop_focus()
        else:
            self.pet.start_focus(25, FocusTimer.MODE_FOCUS)
        self._refresh_menu_labels()

    def _toggle_follow_mouse(self, _w: Optional[Gtk.MenuItem]) -> None:
        self.pet.set_follow_mouse(not self.pet.follow_mouse)
        self._refresh_menu_labels()

    def _go_home_and_save(self) -> None:
        self.pet.go_home()
        self.config.last_x = int(self.pet.home[0])
        self.config.last_y = int(self.pet.home[1])
        self._save_config()

    def _toggle_pause_reminders(self, _w: Optional[Gtk.MenuItem]) -> None:
        self.reminders.paused = not self.reminders.paused
        if self.reminders.paused:
            self.reminders.dismiss()
        self._refresh_menu_labels()

    def toggle_ghost_mode(self) -> bool:
        self.pet.ghost_mode = not self.pet.ghost_mode
        if self.pet.ghost_mode:
            self.pet.pointer_hovering = False
            self.pet.hovered_part = None
            self.pet.hovered_quick_btn = None
        self.renderer.hovered_focus_pill = False
        self.update_input_shape(force=True)
        self._refresh_menu_labels()
        self.queue_draw()
        return False

    def _run_quick_action(self, act: str) -> None:
        if act == "feed":
            self.pet.start_feeding(random.choice(("apple", "banana", "carrot", "sugarcane", "modak", "laddu")))
        elif act == "fetch":
            self.start_cross_screen_fetch()
        elif act == "water":
            self._log_water_and_refresh()
        elif act == "focus":
            self._toggle_quick_focus()
        elif act == "sleep":
            self.pet.wake_up() if self.pet.state == "sleep" else self.pet.sleep()
        elif act == "prefs":
            self._open_preferences()
        self._refresh_menu_labels()
        self.queue_draw()

    def _toggle_mute(self, _w: Optional[Gtk.MenuItem]) -> None:
        self.config.sounds_enabled = not self.config.sounds_enabled
        self.sound.configure(self.config.sounds_enabled, self.config.volume)
        self._refresh_menu_labels()
        self._save_config()

    # ------------------------------------------------------------------
    # Cross-screen fetch ball overlay
    # ------------------------------------------------------------------
    def start_cross_screen_fetch(self) -> bool:
        if self._using_layer_shell:
            return self.pet.toss_toy("ball")
        start_x = self.pet.x + self.geometry.origin_x
        start_y = self.pet.y + self.geometry.origin_y - 10.0
        direction_x = -1.0 if start_x > (self.screen_x + self.screen_w / 2.0) else 1.0
        self._fetch_ball = {
            "x": start_x,
            "y": start_y,
            "vx": direction_x * random.uniform(7.5, 11.5),
            "vy": random.uniform(-11.0, -7.5),
            "angle": 0.0,
            "landed": 0.0,
        }
        if self._fetch_win is None:
            self._fetch_win = FetchBallWindow()
        self._fetch_win.sync_position(start_x, start_y, 0.0)
        self._fetch_win.show_all()
        self.sound.play("toy")
        return True

    def _step_fetch_ball(self) -> None:
        if self._fetch_ball is None or self._fetch_win is None:
            return
        b = self._fetch_ball
        if b["landed"] == 0.0:
            b["vy"] += 0.55
            b["x"] += b["vx"]
            b["y"] += b["vy"]
            b["angle"] += b["vx"] * 0.045

            min_x = self.screen_x + 24.0
            max_x = self.screen_x + self.screen_w - 24.0
            floor_y = self.screen_y + self.screen_h - 24.0

            if b["x"] < min_x:
                b["x"] = min_x
                b["vx"] = abs(b["vx"]) * 0.72
            elif b["x"] > max_x:
                b["x"] = max_x
                b["vx"] = -abs(b["vx"]) * 0.72

            if b["y"] >= floor_y:
                b["y"] = floor_y
                if abs(b["vy"]) < 2.2:
                    b["vy"] = 0.0
                    b["vx"] *= 0.85
                    if abs(b["vx"]) < 0.35:
                        b["landed"] = 1.0
                        self.pet.start_fetch(b["x"], b["y"])
                else:
                    b["vy"] = -abs(b["vy"]) * 0.62
                    b["vx"] *= 0.88
                    self.sound.play("toy")

            self._fetch_win.sync_position(b["x"], b["y"], b["angle"])
        elif self.pet.fetch_target is None:
            self._fetch_win.hide()
            self._fetch_ball = None
            self._save_config()

    # ------------------------------------------------------------------
    # Screenshot hiding & configurable global hotkeys
    # ------------------------------------------------------------------
    def manual_hide(self, safety_ms: int) -> None:
        if not self.get_visible():
            return
        self.hide()
        self._refresh_menu_labels()
        GLib.timeout_add(safety_ms, self._reveal)

    def toggle_hidden(self) -> bool:
        self._hidden_by_fullscreen = False
        if self.get_visible() and self.pet.fade_target > 0.5:
            # Smooth fade out before hiding
            self.pet.fade_target = 0.0
        else:
            self.pet.fade_target = 1.0
            self.pet.window_alpha = 0.05
            self.show_all()
        self._refresh_menu_labels()
        return False

    def _auto_hide_for_screenshot(self) -> bool:
        if not self.get_visible() or not self.config.auto_hide_on_printscreen:
            return False
        self.hide()
        GLib.timeout_add(AUTO_HIDE_MS, self._reveal)
        return False

    def _reveal(self) -> bool:
        if not self.get_visible():
            self.show_all()
            self._refresh_menu_labels()
        return False

    def _hotkey_matches(self, key, configured_name: str) -> bool:
        if not configured_name:
            return False
        target = getattr(pynput_keyboard.Key, configured_name, None)
        return target is not None and key == target

    def _start_hotkey_listener(self) -> None:
        if self._kb_listener is not None:
            try:
                if self._kb_listener.is_alive():
                    return
            except Exception:
                pass
        if not PYNPUT_AVAILABLE:
            print("pynput not installed — global hotkeys disabled. Install: sudo apt install python3-pynput")
            return

        def on_press(key) -> None:
            try:
                if self._hotkey_matches(key, self.config.hotkey_toggle):
                    GLib.idle_add(self.toggle_hidden)
                elif self._hotkey_matches(key, self.config.hotkey_log_water):
                    GLib.idle_add(self._log_water_and_refresh)
                elif self._hotkey_matches(key, self.config.hotkey_focus):
                    GLib.idle_add(self._toggle_quick_focus)
                elif self._hotkey_matches(key, self.config.hotkey_toss_ball):
                    GLib.idle_add(self.start_cross_screen_fetch)
                elif self._hotkey_matches(key, self.config.hotkey_ghost):
                    GLib.idle_add(self.toggle_ghost_mode)
                elif (
                    self.config.auto_hide_on_printscreen
                    and key == pynput_keyboard.Key.print_screen
                ):
                    GLib.idle_add(self._auto_hide_for_screenshot)
            except Exception:
                pass

        try:
            self._kb_listener = pynput_keyboard.Listener(on_press=on_press)
            self._kb_listener.daemon = True
            self._kb_listener.start()
        except Exception as exc:
            self._kb_listener = None
            print("Could not start keyboard listener:", exc)

    # ------------------------------------------------------------------
    # Click-through mask & native cursor feedback
    # ------------------------------------------------------------------
    def _set_cursor_name(self, name: str) -> None:
        if name == self._last_cursor_name:
            return
        win = self.get_window()
        if win is None:
            return
        try:
            cursor = Gdk.Cursor.new_from_name(self._display, name) if name != "default" else None
            win.set_cursor(cursor)
            self._last_cursor_name = name
        except Exception:
            pass

    def on_map(self, _widget: Gtk.Widget, _event: Gdk.Event) -> bool:
        self.update_input_shape(force=True)
        return False

    def update_input_shape(self, force: bool = False) -> None:
        win = self.get_window()
        if win is None:
            return

        if self.pet.ghost_mode:
            key: tuple = ("ghost",)
            if not force and key == self._last_input_key:
                return
            try:
                win.input_shape_combine_region(cairo.Region(), 0, 0)
                self._last_input_key = key
            except Exception as exc:
                print("Could not set ghost input shape:", exc)
            return

        layout = self.renderer.last_reminder_layout if self.reminders.prompt_active else None
        qbar = self.renderer.last_quick_bar_layout
        undo_lay = self.renderer.last_undo_layout
        tour_lay = self.renderer.last_tour_layout
        focus_rect = self.renderer.last_focus_pill_rect
        extra_list: list[Rect] = []
        if layout is not None:
            extra_list.append(layout.bubble_rect)
        if qbar is not None:
            extra_list.append(qbar.bar_rect)
        if undo_lay is not None:
            extra_list.append(undo_lay.pill_rect)
        if tour_lay is not None:
            extra_list.append(tour_lay.pill_rect)
        if focus_rect is not None:
            extra_list.append(focus_rect)

        include_bubble = bool(
            self.reminders.prompt_active
            or self.focus.active
            or self.pet.onboarding_step is not None
            or self.pet.undo_ticks_left > 0
            or (self.config.quick_bar_enabled and self.pet.hover_alpha > 0.05)
        )
        key = (
            self.pet.direction,
            self.geometry.scale,
            include_bubble,
            tuple(r.to_int_tuple() for r in extra_list),
        )
        if not force and key == self._last_input_key:
            return

        try:
            region = cairo.Region()
            for x, y, w, h in self.geometry.input_shape_rects(
                direction=self.pet.direction,
                include_bubble_zone=include_bubble,
                extra_rects=tuple(extra_list),
            ):
                region.union(cairo.Region(cairo.RectangleInt(x, y, w, h)))
            win.input_shape_combine_region(region, 0, 0)
            self._last_input_key = key
        except Exception as exc:
            print("Could not set input shape:", exc)

    # ------------------------------------------------------------------
    # Mouse input
    # ------------------------------------------------------------------
    def on_button_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            tour_lay = self.renderer.last_tour_layout
            if tour_lay is not None and tour_lay.button_rect.contains(event.x, event.y):
                finished = self.pet.advance_onboarding()
                if finished:
                    self._save_config()
                self.update_input_shape(force=True)
                self.queue_draw()
                return True

            if self.reminders.prompt_active:
                layout = self.renderer.last_reminder_layout
                if layout is not None:
                    if layout.yes_rect.contains(event.x, event.y):
                        self.pet.confirm_reminder()
                        self._save_config()
                        self._refresh_menu_labels()
                        self.update_input_shape(force=True)
                        return True
                    if layout.snooze_rect.contains(event.x, event.y):
                        self.pet.snooze_water_reminder()
                        self.update_input_shape(force=True)
                        return True

            undo_lay = self.renderer.last_undo_layout
            if undo_lay is not None and undo_lay.button_rect.contains(event.x, event.y):
                self.pet.undo_water_log()
                self._save_config()
                self._refresh_menu_labels()
                self.update_input_shape(force=True)
                return True

            qbar = self.renderer.last_quick_bar_layout
            if qbar is not None:
                for act, rect in qbar.buttons.items():
                    if rect.contains(event.x, event.y):
                        self._run_quick_action(act)
                        return True

            focus_rect = self.renderer.last_focus_pill_rect
            if focus_rect is not None and focus_rect.contains(event.x, event.y):
                self.pet.stop_focus()
                self._refresh_menu_labels()
                self.update_input_shape(force=True)
                self.queue_draw()
                return True

        if event.button == 1 and self.pet.action == "toy" and self.pet.toy is not None:
            tx, ty = self.geometry.local_to_window(
                float(self.pet.toy["x"]), float(self.pet.toy["y"]), self.pet.direction
            )
            if math.hypot(event.x - tx, event.y - ty) <= 18.0 * self.geometry.scale:
                self.pet.toy["vy"] = -3.8
                self.pet.toy["vx"] = 0.9 if self.pet.config.pet_style == "photo" else -1.2
                self.pet.toy_bump_ticks = 14
                self.pet.spawn_sparkles(5)
                self.sound.play("toy")
                return True

        if event.button == 1 and event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            if not self.pet.dragging:
                self._skip_next_release = True
                self._mouse_pressed = False
                self.pet.trigger_double_click()
            return True

        if event.button == 1:
            self.sound.play("click")
            self._mouse_pressed = True
            self._mouse_down_x = event.x
            self._mouse_down_y = event.y
            self._drag_offset = (event.x, event.y)
            return True

        if event.button == 3:
            self._refresh_menu_labels()
            self.menu.popup_at_pointer(event)
            return True

        return True

    def on_button_release(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button != 1:
            return True

        if self._skip_next_release:
            self._skip_next_release = False
            self._mouse_pressed = False
            return True

        was_dragging = self.pet.dragging
        self._mouse_pressed = False

        if was_dragging:
            self.pet.end_drag()
            self._set_cursor_name("grab")
            if not self._using_layer_shell:
                self.move(int(self.pet.x), int(self.pet.y))
            if self.config.remember_position:
                self.config.last_x = int(self.pet.x)
                self.config.last_y = int(self.pet.y)
                self._save_config()
        else:
            part = self.geometry.hit_test_part(
                self._mouse_down_x, self._mouse_down_y, self.pet.direction
            )
            if part is not None:
                self.pet.handle_body_part_click(part)

        return True

    def on_motion(self, _widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        lx, ly = self.geometry.window_to_local(event.x, event.y, self.pet.direction)
        self.pet.hover_x = max(-1.0, min(1.0, (lx - 20.0) / 30.0))
        self.pet.hover_y = max(-1.0, min(1.0, (ly + 10.0) / 28.0))
        self.pet.pointer_hovering = True

        part = self.geometry.hit_test_part(event.x, event.y, self.pet.direction)
        self.pet.hovered_part = part
        self.pet.hovered_quick_btn = None
        self.renderer.hovered_focus_pill = False

        # Native cursor feedback across tour, reminders, undo, quick bar, and body
        if self.pet.dragging:
            self._set_cursor_name("grabbing")
        else:
            over_btn = False
            tour_lay = self.renderer.last_tour_layout
            if tour_lay is not None and tour_lay.button_rect.contains(event.x, event.y):
                over_btn = True
            rem_lay = self.renderer.last_reminder_layout
            if rem_lay is not None and (
                rem_lay.yes_rect.contains(event.x, event.y)
                or rem_lay.snooze_rect.contains(event.x, event.y)
            ):
                over_btn = True
            undo_lay = self.renderer.last_undo_layout
            if undo_lay is not None and undo_lay.button_rect.contains(event.x, event.y):
                over_btn = True
            qbar = self.renderer.last_quick_bar_layout
            if qbar is not None:
                for act, rect in qbar.buttons.items():
                    if rect.contains(event.x, event.y):
                        self.pet.hovered_quick_btn = act
                        over_btn = True
                        break
            focus_rect = self.renderer.last_focus_pill_rect
            self.renderer.hovered_focus_pill = bool(
                focus_rect is not None and focus_rect.contains(event.x, event.y)
            )
            if self.renderer.hovered_focus_pill:
                over_btn = True
            if over_btn:
                self._set_cursor_name("pointer")
            elif part is not None:
                self._set_cursor_name("grab")
            else:
                self._set_cursor_name("default")

        if not self._mouse_pressed or self._using_layer_shell:
            return True

        if not self.pet.dragging:
            if math.hypot(event.x - self._mouse_down_x, event.y - self._mouse_down_y) < 5:
                return True
            self.pet.begin_drag()
            self._set_cursor_name("grabbing")

        ptr = self._display.get_default_seat().get_pointer()
        _, px, py = ptr.get_position()
        self.pet.x, self.pet.y = self.geometry.clamp_to_screen(
            px - self._drag_offset[0],
            py - self._drag_offset[1],
            self.screen_w,
            self.screen_h,
            self.screen_x,
            self.screen_y,
            bottom_margin=self.config.bottom_margin,
            edge_margin=self.config.edge_margin,
        )
        self.move(int(self.pet.x), int(self.pet.y))
        return True

    def on_leave(self, _widget: Gtk.Widget, _event: Gdk.EventCrossing) -> bool:
        self.pet.hover_x = 0.0
        self.pet.hover_y = 0.0
        self.pet.pointer_hovering = False
        self.pet.hovered_quick_btn = None
        self.renderer.hovered_focus_pill = False
        if not self.pet.dragging:
            self.pet.hovered_part = None
            self._set_cursor_name("default")
        return False

    # ------------------------------------------------------------------
    # Loop, rendering & shutdown
    # ------------------------------------------------------------------
    def tick(self) -> bool:
        if self.pet.follow_mouse:
            ptr = self._display.get_default_seat().get_pointer()
            _, px, py = ptr.get_position()
            self.pet.set_cursor_target(px, py)

        self._step_fetch_ball()

        if self.pet.frame % 25 == 0:
            self._sync_monitor_bounds()
            self.pet.update_environment(
                self._env.idle_ms,
                self._env.music_playing,
                music_track=self._env.music_track,
                battery_percent=self._env.battery_percent,
                battery_charging=self._env.battery_charging,
            )
            if self.config.auto_hide_on_fullscreen:
                if self._env.fullscreen_active and self.get_visible():
                    self._hidden_by_fullscreen = True
                    self.hide()
                    self._refresh_menu_labels()
                elif not self._env.fullscreen_active and self._hidden_by_fullscreen:
                    self._hidden_by_fullscreen = False
                    self._reveal()

        moved = self.pet.tick()
        if moved and not self._using_layer_shell:
            self.move(int(self.pet.x), int(self.pet.y))

        # Complete smooth F9 fade-out hide once alpha reaches 0
        if self.pet.fade_target == 0.0 and self.pet.window_alpha <= 0.03 and self.get_visible():
            self.hide()
            self._refresh_menu_labels()

        self.update_input_shape()

        if self.pet.frame % 25 == 0:
            if self.focus.active or self.tray.available:
                self._refresh_menu_labels()
            if (
                not self._using_layer_shell
                and self.get_visible()
                and not self.menu.get_visible()
                and self._prefs_dialog is None
            ):
                win = self.get_window()
                if win is not None:
                    win.raise_()

        self.queue_draw()
        return True

    def on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        self.renderer.draw(cr, self.pet)
        return False

    def _quit(self) -> None:
        if self.config.remember_position:
            self.config.last_x = int(self.pet.x)
            self.config.last_y = int(self.pet.y)
            self._save_config()
        if self._fetch_win is not None:
            self._fetch_win.destroy()
            self._fetch_win = None
        self._disconnect_screen_signals()
        self._env.stop()
        self._stop_listener()
        if self._tick_source_id is not None:
            GLib.source_remove(self._tick_source_id)
            self._tick_source_id = None
        Gtk.main_quit()

    def _on_destroy(self, _widget: Gtk.Widget) -> None:
        self._disconnect_screen_signals()
        self._env.stop()
        self._stop_listener()
        if self._fetch_win is not None:
            self._fetch_win.destroy()
            self._fetch_win = None
        if self._tick_source_id is not None:
            GLib.source_remove(self._tick_source_id)
            self._tick_source_id = None
        if Gtk.main_level() > 0:
            Gtk.main_quit()

    def _stop_listener(self) -> None:
        listener = self._kb_listener
        self._kb_listener = None
        if listener is not None:
            def _stop() -> None:
                try:
                    listener.stop()
                except Exception:
                    pass

            threading.Thread(target=_stop, daemon=True).start()


def main() -> None:
    lock = SingleInstanceLock()
    if not lock.acquire():
        print("Desktop Elephant is already running.")
        return

    try:
        app = DesktopPet()
        app.show_all()

        def handle_sig(_signum, _frame) -> None:
            GLib.idle_add(app._quit)

        signal.signal(signal.SIGINT, handle_sig)
        signal.signal(signal.SIGTERM, handle_sig)
        Gtk.main()
    finally:
        lock.release()
