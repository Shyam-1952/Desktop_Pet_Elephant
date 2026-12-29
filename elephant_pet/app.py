"""GTK3 + X11/Wayland window shell for the Desktop Baby Elephant pet."""

from __future__ import annotations

import math
import os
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
from .focus import FocusTimer
from .geometry import PetGeometry, Rect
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

        # Use POPUP (X11 override-redirect) so Mutter excludes the pet from
        # _NET_CLIENT_LIST_STACKING and focus-stealing logic.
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
        self._tick_source_id = GLib.timeout_add(TICK_MS, self.tick)

    # ------------------------------------------------------------------
    # Config & live updates
    # ------------------------------------------------------------------
    def _save_config(self) -> None:
        save_config(self.config, self._config_path)

    def _apply_preferences(self, updated: PetConfig) -> None:
        scale_changed = abs(updated.draw_scale - self.config.draw_scale) > 1e-4
        monitor_changed = updated.monitor_mode != self.config.monitor_mode

        for field_name in (
            "theme",
            "outfit",
            "draw_scale",
            "walk_speed",
            "remember_position",
            "auto_hide_on_printscreen",
            "sounds_enabled",
            "volume",
            "monitor_mode",
            "reminders_enabled",
            "reminder_interval_min",
            "reminder_snooze_min",
            "daily_water_goal",
            "break_reminders_enabled",
            "break_interval_min",
            "quiet_hours_enabled",
            "quiet_start_hour",
            "quiet_end_hour",
        ):
            setattr(self.config, field_name, getattr(updated, field_name))
        self.config.sanitize()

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
            on_close=lambda: setattr(self, "_prefs_dialog", None),
        )
        self._prefs_dialog.show_all()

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

        self.menu.append(Gtk.SeparatorMenuItem())

        self.menu.append(
            self._build_submenu(
                "Feed",
                [
                    ("Apple", lambda _w: self.pet.start_feeding("apple")),
                    ("Banana", lambda _w: self.pet.start_feeding("banana")),
                    ("Carrot", lambda _w: self.pet.start_feeding("carrot")),
                ],
            )
        )
        self.menu.append(
            self._build_submenu(
                "Play & Gestures",
                [
                    ("Wave Trunk", lambda _w: self.pet.trigger_action("wave")),
                    ("Flap Ears", lambda _w: self.pet.trigger_action("flap")),
                    ("Spray Water", lambda _w: self.pet.trigger_action("spray")),
                    ("Trumpet!", lambda _w: self.pet.trigger_action("trumpet")),
                    ("Dance!", lambda _w: self.pet.trigger_action("dance")),
                    ("Yawn & Stretch", lambda _w: self.pet.trigger_action("yawn")),
                    ("Blow Bubbles", lambda _w: self.pet.trigger_action("bubbles")),
                    ("Toss Ball", lambda _w: self.pet.toss_toy("ball")),
                    ("Toss Peanut", lambda _w: self.pet.toss_toy("peanut")),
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
        self._water_status_item.set_label(f"Log Water Cup ({water_lbl})")
        self._pause_reminders_item.set_label(
            "Resume Reminders" if self.reminders.paused else "Pause Reminders"
        )
        self._mute_item.set_label(
            "Unmute Sounds" if not self.config.sounds_enabled else "Mute Sounds"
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
        self._refresh_menu_labels()

    def _toggle_quick_focus(self) -> None:
        if self.focus.active:
            self.pet.stop_focus()
        else:
            self.pet.start_focus(25, FocusTimer.MODE_FOCUS)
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

    def _toggle_mute(self, _w: Optional[Gtk.MenuItem]) -> None:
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
        self._refresh_menu_labels()
        GLib.timeout_add(safety_ms, self._reveal)

    def toggle_hidden(self) -> bool:
        if self.get_visible():
            self.hide()
        else:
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
    # Click-through mask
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
        if event.button == 1 and self.reminders.prompt_active:
            layout = self.renderer.last_reminder_layout
            if layout is not None:
                if layout.yes_rect.contains(event.x, event.y):
                    self.pet.confirm_reminder()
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

        if not self._mouse_pressed or self._using_layer_shell:
            return True

        if not self.pet.dragging:
            if math.hypot(event.x - self._mouse_down_x, event.y - self._mouse_down_y) < 5:
                return True
            self.pet.begin_drag()

        ptr = self._display.get_default_seat().get_pointer()
        _, px, py = ptr.get_position()
        self.pet.x, self.pet.y = self.geometry.clamp_to_screen(
            px - self._drag_offset[0],
            py - self._drag_offset[1],
            self.screen_w,
            self.screen_h,
            self.screen_x,
            self.screen_y,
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
        if moved and not self._using_layer_shell:
            self.move(int(self.pet.x), int(self.pet.y))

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
    app = DesktopPet()
    app.show_all()

    def handle_sig(_signum, _frame) -> None:
        GLib.idle_add(app._quit)

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)
    Gtk.main()
