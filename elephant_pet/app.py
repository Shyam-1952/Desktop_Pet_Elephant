"""GTK3 + X11 window shell for the Desktop Baby Elephant pet."""

from __future__ import annotations

import math
import os
import signal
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
    GESTURE_TICKS,
    MANUAL_HIDE_SAFETY_MS,
    TICK_MS,
)
from .geometry import PetGeometry, Rect
from .preferences import PreferencesDialog
from .reminders import WaterReminderController
from .renderer import ElephantRenderer
from .state import PetState

try:
    from pynput import keyboard as pynput_keyboard

    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False


class DesktopPet(Gtk.Window):
    """Frameless, click-through, override-redirect desktop elephant window."""

    def __init__(self, config_path: Optional[str] = None) -> None:
        # Use POPUP (X11 override-redirect) so Mutter excludes the pet from
        # _NET_CLIENT_LIST_STACKING and focus-stealing logic.
        super().__init__(type=Gtk.WindowType.POPUP)

        self._config_path = config_path
        self.config: PetConfig = load_config(config_path)
        self.geometry = PetGeometry(scale=self.config.draw_scale)
        self.sound = SoundManager(
            enabled=self.config.sounds_enabled,
            volume=self.config.volume,
        )
        self.reminders = WaterReminderController(
            self.config,
            on_save=self._save_config,
        )
        self.renderer = ElephantRenderer()

        self._is_wayland = os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        if self._is_wayland:
            print(
                "Note: Wayland session detected. Click-through, override-redirect, "
                "and global hotkeys work best on X11."
            )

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

        display = screen.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        geo = monitor.get_geometry()
        self.screen_w = geo.width
        self.screen_h = geo.height

        self.pet = PetState(
            config=self.config,
            geometry=self.geometry,
            screen_w=self.screen_w,
            screen_h=self.screen_h,
            sound=self.sound,
            reminders=self.reminders,
        )

        # Pointer tracking
        self._mouse_pressed = False
        self._mouse_down_x = 0.0
        self._mouse_down_y = 0.0
        self._drag_offset = (0.0, 0.0)
        self._skip_next_release = False
        self._last_input_key: Optional[tuple] = None
        self._prefs_dialog: Optional[PreferencesDialog] = None
        self._kb_listener = None
        self._tick_source_id: Optional[int] = None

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

        self.move(int(self.pet.x), int(self.pet.y))
        self._build_menu()
        self._start_hotkey_listener()
        self._tick_source_id = GLib.timeout_add(TICK_MS, self.tick)

    # ------------------------------------------------------------------
    # Config & live updates
    # ------------------------------------------------------------------
    def _save_config(self) -> None:
        save_config(self.config, self._config_path)

    def _apply_preferences(self, updated: PetConfig) -> None:
        scale_changed = abs(updated.draw_scale - self.config.draw_scale) > 1e-4
        self.config.draw_scale = updated.draw_scale
        self.config.walk_speed = updated.walk_speed
        self.config.remember_position = updated.remember_position
        self.config.auto_hide_on_printscreen = updated.auto_hide_on_printscreen
        self.config.sounds_enabled = updated.sounds_enabled
        self.config.volume = updated.volume
        self.config.reminders_enabled = updated.reminders_enabled
        self.config.reminder_interval_min = updated.reminder_interval_min
        self.config.reminder_snooze_min = updated.reminder_snooze_min
        self.config.daily_water_goal = updated.daily_water_goal
        self.config.sanitize()

        self.sound.configure(self.config.sounds_enabled, self.config.volume)
        if scale_changed:
            self.geometry = PetGeometry(scale=self.config.draw_scale)
            self.set_size_request(self.geometry.win_w, self.geometry.win_h)
            self.resize(self.geometry.win_w, self.geometry.win_h)
            self.pet.update_geometry(self.geometry, self.screen_w, self.screen_h)
            self.move(int(self.pet.x), int(self.pet.y))
            self.update_input_shape(force=True)

        self._refresh_menu_labels()
        self._save_config()
        self.queue_draw()

    def _open_preferences(self) -> None:
        if self._prefs_dialog is not None:
            self._prefs_dialog.present()
            return

        def on_closed() -> None:
            self._prefs_dialog = None

        self._prefs_dialog = PreferencesDialog(
            config=self.config,
            on_apply=self._apply_preferences,
            on_reset_water=lambda: (self.reminders.reset_today(), self._refresh_menu_labels()),
            on_close=on_closed,
        )
        self._prefs_dialog.show_all()

    # ------------------------------------------------------------------
    # Context menu
    # ------------------------------------------------------------------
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

        self.menu.append(Gtk.SeparatorMenuItem())

        for label, food in (
            ("Feed Apple", "apple"),
            ("Feed Banana", "banana"),
            ("Feed Carrot", "carrot"),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda _w, f=food: self.pet.start_feeding(f))
            self.menu.append(item)

        self.menu.append(Gtk.SeparatorMenuItem())

        for label, gesture in (
            ("Wave Trunk", "wave"),
            ("Flap Ears", "flap"),
            ("Spray Water", "spray"),
            ("Trumpet!", "trumpet"),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda _w, g=gesture: self.pet.trigger_action(g, GESTURE_TICKS))
            self.menu.append(item)

        self.menu.append(Gtk.SeparatorMenuItem())

        self._water_status_item = Gtk.MenuItem(label="")
        self._water_status_item.connect("activate", lambda _w: self.pet.confirm_drank_water())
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
        self._water_status_item.set_label(
            f"\U0001F4A7 Log Cup ({self.reminders.progress_label()})"
        )
        self._pause_reminders_item.set_label(
            "Resume Reminders" if self.reminders.paused else "Pause Reminders"
        )
        self._mute_item.set_label(
            "Unmute Sounds" if not self.config.sounds_enabled else "Mute Sounds"
        )

    def _go_home_and_save(self) -> None:
        self.pet.go_home()
        self.config.last_x = int(self.pet.home[0])
        self.config.last_y = int(self.pet.home[1])
        self._save_config()

    def _toggle_pause_reminders(self, _w: Gtk.MenuItem) -> None:
        self.reminders.paused = not self.reminders.paused
        if self.reminders.paused:
            self.reminders.dismiss()
        self._refresh_menu_labels()

    def _toggle_mute(self, _w: Gtk.MenuItem) -> None:
        self.config.sounds_enabled = not self.config.sounds_enabled
        self.sound.configure(self.config.sounds_enabled, self.config.volume)
        self._refresh_menu_labels()
        self._save_config()

    # ------------------------------------------------------------------
    # Screenshot hiding & global hotkeys
    # ------------------------------------------------------------------
    def manual_hide(self, safety_ms: int) -> None:
        if not self.get_visible():
            return
        self.hide()
        GLib.timeout_add(safety_ms, self._reveal)

    def toggle_hidden(self) -> bool:
        if self.get_visible():
            self.hide()
        else:
            self.show_all()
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
        return False

    def _start_hotkey_listener(self) -> None:
        if self._kb_listener is not None:
            try:
                if self._kb_listener.is_alive():
                    return
            except Exception:
                pass
        if not PYNPUT_AVAILABLE:
            print(
                "pynput not installed — F9 hide/show and Print Screen auto-hide "
                "disabled. Install with: sudo apt install python3-pynput"
            )
            return

        def on_press(key) -> None:
            try:
                if key == pynput_keyboard.Key.f9:
                    GLib.idle_add(self.toggle_hidden)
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
    # Click-through mask (single source of truth from geometry + bubble)
    # ------------------------------------------------------------------
    def on_map(self, _widget: Gtk.Widget, _event: Gdk.Event) -> bool:
        self.update_input_shape(force=True)
        return False

    def update_input_shape(self, force: bool = False) -> None:
        win = self.get_window()
        if win is None:
            return

        layout = self.renderer.last_reminder_layout if self.reminders.prompt_active else None
        extra: tuple[Rect, ...] = (layout.bubble_rect,) if layout is not None else ()
        include_bubble = self.reminders.prompt_active
        key = (
            self.pet.direction,
            self.geometry.scale,
            include_bubble,
            layout.bubble_rect.to_int_tuple() if layout is not None else None,
        )
        if not force and key == self._last_input_key:
            return

        try:
            region = cairo.Region()
            for x, y, w, h in self.geometry.input_shape_rects(
                direction=self.pet.direction,
                include_bubble_zone=include_bubble,
                extra_rects=extra,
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
        # Check inline water reminder bubble buttons first
        if event.button == 1 and self.reminders.prompt_active:
            layout = self.renderer.last_reminder_layout
            if layout is not None:
                if layout.yes_rect.contains(event.x, event.y):
                    self.pet.confirm_drank_water()
                    self._refresh_menu_labels()
                    self.update_input_shape(force=True)
                    return True
                if layout.snooze_rect.contains(event.x, event.y):
                    self.pet.snooze_water_reminder()
                    self.update_input_shape(force=True)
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
        # Subtle eye gaze tracking on gentle hover inside the pet
        lx, ly = self.geometry.window_to_local(event.x, event.y, self.pet.direction)
        self.pet.hover_x = max(-1.0, min(1.0, (lx - 20.0) / 30.0))
        self.pet.hover_y = max(-1.0, min(1.0, (ly + 10.0) / 28.0))

        if not self._mouse_pressed:
            return True

        if not self.pet.dragging:
            if math.hypot(event.x - self._mouse_down_x, event.y - self._mouse_down_y) < 5:
                return True
            self.pet.begin_drag()

        ptr = self.get_display().get_default_seat().get_pointer()
        _, px, py = ptr.get_position()
        nx = px - self._drag_offset[0]
        ny = py - self._drag_offset[1]
        self.pet.x, self.pet.y = self.geometry.clamp_to_screen(
            nx, ny, self.screen_w, self.screen_h
        )
        self.move(int(self.pet.x), int(self.pet.y))
        return True

    def on_leave(self, _widget: Gtk.Widget, _event: Gdk.EventCrossing) -> bool:
        self.pet.hover_x = 0.0
        self.pet.hover_y = 0.0
        return False

    # ------------------------------------------------------------------
    # Loop, rendering & shutdown
    # ------------------------------------------------------------------
    def tick(self) -> bool:
        moved = self.pet.tick()
        if moved:
            self.move(int(self.pet.x), int(self.pet.y))

        self.update_input_shape()

        # Keep override-redirect window visually on top without touching WM focus
        if (
            self.pet.frame % 25 == 0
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
        self._stop_listener()
        if self._tick_source_id is not None:
            GLib.source_remove(self._tick_source_id)
            self._tick_source_id = None
        Gtk.main_quit()

    def _on_destroy(self, _widget: Gtk.Widget) -> None:
        self._stop_listener()
        if self._tick_source_id is not None:
            GLib.source_remove(self._tick_source_id)
            self._tick_source_id = None
        if Gtk.main_level() > 0:
            Gtk.main_quit()

    def _stop_listener(self) -> None:
        if self._kb_listener is not None:
            try:
                self._kb_listener.stop()
            except Exception:
                pass
            self._kb_listener = None


def main() -> None:
    app = DesktopPet()
    app.show_all()

    def handle_sig(_signum, _frame) -> None:
        GLib.idle_add(app._quit)

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)
    Gtk.main()
