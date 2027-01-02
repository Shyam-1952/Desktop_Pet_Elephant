"""Modern styled GTK3 Preferences with live preview, swatches, interactive chart, and UX controls."""

from __future__ import annotations

import datetime
import math
import random
from typing import Callable, Optional

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from .autostart import is_autostart_enabled, set_autostart
from .config import PetConfig, VALID_HOTKEYS
from .constants import OUTFIT_LABELS, OUTFIT_UNLOCK_LEVEL, THEMES
from .geometry import PetGeometry
from .monitors import MonitorBounds
from .renderer import ElephantRenderer
from .state import PetState
from .theme_css import apply_prefs_css


def _make_swatch_pixbuf(rgb: tuple[float, float, float], size: int = 14) -> GdkPixbuf.Pixbuf:
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surf)
    cr.set_source_rgb(*rgb)
    cr.arc(size / 2.0, size / 2.0, size / 2.0 - 1.0, 0, 2 * math.pi)
    cr.fill_preserve()
    cr.set_source_rgba(0, 0, 0, 0.25)
    cr.set_line_width(1.0)
    cr.stroke()
    return Gdk.pixbuf_get_from_surface(surf, 0, 0, size, size)


class _PetPreviewWidget(Gtk.DrawingArea):
    """Live animated mini elephant preview inside Preferences."""

    def __init__(self, config: PetConfig) -> None:
        super().__init__()
        self.set_size_request(180, 130)
        self.get_style_context().add_class("elephant-card")
        self._cfg = config.copy()
        self._geo = PetGeometry(scale=1.05)
        self._pet = PetState(
            config=self._cfg,
            geometry=self._geo,
            screen_w=240,
            screen_h=180,
            rng=random.Random(1),
        )
        self._pet.onboarding_step = None
        self._pet.direction = 1
        self._pet.facing_scale = 1.0
        self._renderer = ElephantRenderer()
        self.connect("draw", self._on_draw)
        self.connect("destroy", self._on_destroy)
        self._timer = GLib.timeout_add(60, self._tick)

    def update_preview(
        self,
        theme: str,
        outfit: str,
        seasonal: bool,
        opacity: float,
        show_tilakam: bool = True,
        show_jewelry: bool = True,
        pet_style: str = "photo",
    ) -> None:
        self._cfg.pet_style = pet_style
        self._cfg.theme = theme
        self._cfg.outfit = outfit
        self._cfg.seasonal_outfits = seasonal
        self._cfg.show_tilakam = show_tilakam
        self._cfg.show_jewelry = show_jewelry
        self._cfg.opacity = opacity
        self._cfg.sanitize()
        self.queue_draw()

    def _tick(self) -> bool:
        self._pet.tick()
        self.queue_draw()
        return True

    def _on_destroy(self, _w: Gtk.Widget) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        cr.save()
        cr.translate((w - self._geo.win_w) / 2.0, h / 2.0 - self._geo.origin_y + 12.0)
        self._renderer.draw(cr, self._pet)
        cr.restore()
        return False


class _HydrationChart(Gtk.DrawingArea):
    """Interactive 7-day Cairo bar chart with hover tooltips & click-to-adjust."""

    def __init__(self, config: PetConfig, on_adjust_day: Callable[[str, int], None]) -> None:
        super().__init__()
        self._config = config
        self._on_adjust_day = on_adjust_day
        self._bar_hits: list[tuple[float, float, str, int]] = []
        self.set_size_request(380, 114)
        self.set_has_tooltip(True)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.connect("draw", self._on_draw)
        self.connect("query-tooltip", self._on_query_tooltip)
        self.connect("button-press-event", self._on_click)

    def refresh(self, config: PetConfig) -> None:
        self._config = config
        self.queue_draw()

    def _hit_bar(self, x: float) -> Optional[tuple[str, int]]:
        for x0, x1, d_str, count in self._bar_hits:
            if x0 <= x <= x1:
                return (d_str, count)
        return None

    def _on_query_tooltip(self, _w, x, _y, _kb, tooltip: Gtk.Tooltip) -> bool:
        hit = self._hit_bar(x)
        if hit is None:
            return False
        d_str, count = hit
        goal = self._config.daily_water_goal
        tooltip.set_text(f"{d_str}: {count} / {goal} cups\nClick +1  ·  Shift+click −1")
        return True

    def _on_click(self, _w, event: Gdk.EventButton) -> bool:
        if event.button != 1:
            return False
        hit = self._hit_bar(event.x)
        if hit is None:
            return False
        d_str, count = hit
        delta = -1 if (event.state & Gdk.ModifierType.SHIFT_MASK) else 1
        self._on_adjust_day(d_str, max(0, count + delta))
        self.queue_draw()
        return True

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        history = self._config.recent_history(days=7)
        goal = max(1, self._config.daily_water_goal)
        max_val = max(goal, max((c for _, c in history), default=0), 1)

        pad_l, pad_r, pad_t, pad_b = 14.0, 14.0, 18.0, 22.0
        chart_w = max(40.0, w - pad_l - pad_r)
        chart_h = max(30.0, h - pad_t - pad_b)

        cr.set_source_rgba(0.5, 0.54, 0.62, 0.10)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        goal_y = pad_t + chart_h * (1.0 - goal / max_val)
        cr.save()
        cr.set_source_rgba(0.18, 0.72, 0.44, 0.65)
        cr.set_line_width(1.1)
        cr.set_dash([4.0, 3.0])
        cr.move_to(pad_l, goal_y)
        cr.line_to(w - pad_r, goal_y)
        cr.stroke()
        cr.restore()

        slot_w = chart_w / max(1, len(history))
        bar_w = min(28.0, slot_w * 0.62)
        self._bar_hits = []
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)

        for idx, (d_str, count) in enumerate(history):
            sx = pad_l + idx * slot_w
            bx = sx + (slot_w - bar_w) / 2.0
            bh = max(2.0, chart_h * (count / max_val)) if count > 0 else 2.0
            by = pad_t + chart_h - bh
            self._bar_hits.append((sx, sx + slot_w, d_str, count))

            if count >= goal:
                cr.set_source_rgba(0.18, 0.76, 0.46, 0.92)
            elif count > 0:
                cr.set_source_rgba(0.16, 0.58, 0.90, 0.88)
            else:
                cr.set_source_rgba(0.55, 0.60, 0.68, 0.30)

            r = min(4.0, bar_w / 2.0, bh / 2.0)
            cr.new_path()
            cr.arc(bx + r, by + r, r, math.pi, 1.5 * math.pi)
            cr.arc(bx + bar_w - r, by + r, r, 1.5 * math.pi, 2.0 * math.pi)
            cr.line_to(bx + bar_w, pad_t + chart_h)
            cr.line_to(bx, pad_t + chart_h)
            cr.close_path()
            cr.fill()

            if count > 0:
                cr.set_font_size(9.5)
                cr.set_source_rgba(0.28, 0.32, 0.40, 0.95)
                lbl = str(count)
                ext = cr.text_extents(lbl)
                cr.move_to(bx + (bar_w - ext.width) / 2.0 - ext.x_bearing, max(10.0, by - 3.0))
                cr.show_text(lbl)

            try:
                day_lbl = datetime.date.fromisoformat(d_str).strftime("%a")[:2]
            except ValueError:
                day_lbl = "?"
            cr.set_font_size(9.5)
            cr.set_source_rgba(0.45, 0.49, 0.58, 0.92)
            ext = cr.text_extents(day_lbl)
            cr.move_to(bx + (bar_w - ext.width) / 2.0 - ext.x_bearing, h - 7.0)
            cr.show_text(day_lbl)

        return False


class PreferencesDialog(Gtk.Dialog):
    """Styled tabbed settings window with live preview, swatches, and interactive stats."""

    def __init__(
        self,
        config: PetConfig,
        monitors: list[MonitorBounds],
        on_apply: Callable[[PetConfig], None],
        on_reset_water: Callable[[], None],
        on_adjust_water_day: Callable[[str, int], None],
        on_weekly_summary: Callable[[], str],
        on_replay_tips: Callable[[], None],
        on_reset_home: Callable[[], None],
        on_close: Callable[[], None],
    ) -> None:
        super().__init__(title="Desktop Elephant — Preferences", flags=0)
        apply_prefs_css(self)
        self.set_default_size(470, -1)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_keep_above(True)

        self._config = config
        self._monitors = monitors
        self._on_apply = on_apply
        self._on_reset_water = on_reset_water
        self._on_adjust_water_day = on_adjust_water_day
        self._on_weekly_summary = on_weekly_summary
        self._on_replay_tips = on_replay_tips
        self._on_reset_home = on_reset_home
        self._on_close_cb = on_close
        self._selected_theme = config.theme
        self._swatch_buttons: dict[str, Gtk.ToggleButton] = {}

        self.add_button("Restore Defaults", Gtk.ResponseType.REJECT)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.add_button("Save", Gtk.ResponseType.APPLY)

        notebook = Gtk.Notebook()
        box = self.get_content_area()
        box.set_border_width(10)
        box.add(notebook)

        notebook.append_page(self._build_look_tab(config), Gtk.Label(label="Look & Behavior"))
        notebook.append_page(self._build_wellness_tab(config), Gtk.Label(label="Wellness"))
        notebook.append_page(self._build_system_tab(config), Gtk.Label(label="Hotkeys & System"))

        self.connect("response", self._handle_response)
        self.connect("destroy", lambda _w: self._on_close_cb())

    def _new_grid(self) -> Gtk.Grid:
        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        grid.set_border_width(12)
        return grid

    def _add_row(self, grid: Gtk.Grid, row: int, label: str, widget: Gtk.Widget) -> int:
        grid.attach(Gtk.Label(label=label, xalign=0), 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)
        return row + 1

    def _make_hotkey_combo(self, current: str) -> Gtk.ComboBoxText:
        combo = Gtk.ComboBoxText()
        for key in VALID_HOTKEYS:
            combo.append(key, "Disabled" if key == "" else key.upper())
        combo.set_active_id(current)
        if combo.get_active_id() is None:
            combo.set_active_id("")
        return combo

    def _sync_live_preview(self, *_args) -> None:
        style = self.style_combo.get_active_id() or "photo"
        is_vector = style == "vector"
        if hasattr(self, "_vector_only_widgets"):
            for w in self._vector_only_widgets:
                w.set_sensitive(is_vector)
        theme = self._get_selected_theme()
        outfit = self.outfit_combo.get_active_id() or "auto"
        opacity = self.opacity_adj.get_value() / 100.0
        self._preview.update_preview(
            theme,
            outfit,
            False,
            opacity,
            self.tilakam_chk.get_active(),
            self.jewelry_chk.get_active(),
            style,
        )

    def _get_selected_theme(self) -> str:
        return self._selected_theme

    def _set_selected_theme(self, key: str) -> None:
        self._selected_theme = key if key in THEMES else "classic"
        for k, btn in self._swatch_buttons.items():
            btn.set_active(k == self._selected_theme)

    def _on_swatch_toggled(self, key: str, btn: Gtk.ToggleButton) -> None:
        if btn.get_active():
            self._selected_theme = key
            for k, other in self._swatch_buttons.items():
                if k != key and other.get_active():
                    other.set_active(False)
            self._sync_live_preview()

    def _build_look_tab(self, config: PetConfig) -> Gtk.Widget:
        grid = self._new_grid()
        row = 0

        # Live preview widget + XP bar
        self._preview = _PetPreviewWidget(config)
        grid.attach(self._preview, 0, row, 2, 1)
        row += 1

        lv = config.pet_level()
        into, need, frac = config.xp_progress()
        xp_text = f"Friendship Level {lv} (MAX)" if need == 0 else f"Friendship Level {lv}  ·  {into}/{need} XP"
        xp_bar = Gtk.ProgressBar(show_text=True, text=xp_text)
        xp_bar.set_fraction(frac)
        grid.attach(xp_bar, 0, row, 2, 1)
        row += 1

        # Appearance style (Photorealistic baby elephant vs Cute Vector)
        self.style_combo = Gtk.ComboBoxText()
        self.style_combo.append("photo", "Realistic Baby Elephant (Photo)")
        self.style_combo.append("vector", "Cute Chibi Vector (Themes/Outfits)")
        self.style_combo.set_active_id(config.pet_style)
        self.style_combo.connect("changed", self._sync_live_preview)
        row = self._add_row(grid, row, "Pet style", self.style_combo)

        # Clickable visual theme swatch cards
        swatch_box = Gtk.Box(spacing=6)
        self._swatch_buttons = {}
        for key, pal in THEMES.items():
            tb = Gtk.ToggleButton()
            tb.set_tooltip_text(pal.label)
            img = Gtk.Image.new_from_pixbuf(_make_swatch_pixbuf(pal.skin, size=20))
            tb.set_image(img)
            tb.set_active(key == config.theme)
            tb.connect("toggled", lambda b, k=key: self._on_swatch_toggled(k, b))
            self._swatch_buttons[key] = tb
            swatch_box.pack_start(tb, True, True, 0)
        row = self._add_row(grid, row, "Color theme", swatch_box)

        self.outfit_combo = Gtk.ComboBoxText()
        for key, label in OUTFIT_LABELS.items():
            req = OUTFIT_UNLOCK_LEVEL.get(key, 1)
            display = label if config.pet_level() >= req else f"{label} (Lv. {req})"
            self.outfit_combo.append(key, display)
        self.outfit_combo.set_active_id(config.outfit)
        self.outfit_combo.connect("changed", self._sync_live_preview)
        row = self._add_row(grid, row, "Outfit / accessory", self.outfit_combo)

        self.tilakam_chk = Gtk.CheckButton(label="Show Sri Venkateswara Swamy tilakam")
        self.tilakam_chk.set_active(config.show_tilakam)
        self.tilakam_chk.connect("toggled", self._sync_live_preview)
        grid.attach(self.tilakam_chk, 0, row, 2, 1)
        row += 1

        self.jewelry_chk = Gtk.CheckButton(label="Show temple jewelry (anklet bells & garland)")
        self.jewelry_chk.set_active(config.show_jewelry)
        self.jewelry_chk.connect("toggled", self._sync_live_preview)
        grid.attach(self.jewelry_chk, 0, row, 2, 1)
        row += 1

        self._vector_only_widgets = [
            swatch_box,
            self.outfit_combo,
            self.tilakam_chk,
            self.jewelry_chk,
        ]
        is_vector = config.pet_style == "vector"
        for w in self._vector_only_widgets:
            w.set_sensitive(is_vector)

        self.scale_adj = Gtk.Adjustment(value=config.draw_scale, lower=1.0, upper=3.0, step_increment=0.1)
        scale_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        scale_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.scale_adj)
        scale_widget.set_digits(1)
        preset_row = Gtk.Box(spacing=4)
        for label, val in (("S", 1.2), ("M", 1.7), ("L", 2.0), ("XL", 2.6)):
            pb = Gtk.Button(label=label)
            pb.connect("clicked", lambda _b, v=val: self.scale_adj.set_value(v))
            preset_row.pack_start(pb, True, True, 0)
        scale_col.pack_start(scale_widget, False, False, 0)
        scale_col.pack_start(preset_row, False, False, 0)
        row = self._add_row(grid, row, "Size scale (x)", scale_col)

        self.opacity_adj = Gtk.Adjustment(value=int(round(config.opacity * 100)), lower=40, upper=100, step_increment=5)
        opacity_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.opacity_adj)
        opacity_widget.set_digits(0)
        opacity_widget.connect("value-changed", self._sync_live_preview)
        row = self._add_row(grid, row, "Opacity (%)", opacity_widget)

        self.speed_adj = Gtk.Adjustment(value=config.walk_speed, lower=0.25, upper=2.5, step_increment=0.05)
        speed_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.speed_adj)
        speed_widget.set_digits(2)
        row = self._add_row(grid, row, "Walk speed", speed_widget)

        self.bottom_margin_spin = Gtk.SpinButton.new_with_range(0, 160, 4)
        self.bottom_margin_spin.set_value(config.bottom_margin)
        row = self._add_row(grid, row, "Bottom dock margin (px)", self.bottom_margin_spin)

        self.quick_bar_chk = Gtk.CheckButton(label="Show floating quick-action bar on hover")
        self.quick_bar_chk.set_active(config.quick_bar_enabled)
        grid.attach(self.quick_bar_chk, 0, row, 2, 1)
        row += 1

        self.snap_chk = Gtk.CheckButton(label="Keep elephant docked to nearest screen edge (any side)")
        self.snap_chk.set_active(config.snap_to_edges)
        grid.attach(self.snap_chk, 0, row, 2, 1)
        row += 1

        self.auto_sleep_chk = Gtk.CheckButton(label="Auto-sleep when desktop is idle")
        self.auto_sleep_chk.set_active(config.auto_sleep_enabled)
        grid.attach(self.auto_sleep_chk, 0, row, 2, 1)
        row += 1

        self.auto_sleep_spin = Gtk.SpinButton.new_with_range(1, 120, 1)
        self.auto_sleep_spin.set_value(config.auto_sleep_min)
        row = self._add_row(grid, row, "Idle sleep after (min)", self.auto_sleep_spin)

        self.music_vibe_chk = Gtk.CheckButton(label="Bob head & react when media plays (MPRIS)")
        self.music_vibe_chk.set_active(config.music_vibe_enabled)
        grid.attach(self.music_vibe_chk, 0, row, 2, 1)
        row += 1

        self.fullscreen_hide_chk = Gtk.CheckButton(label="Auto-hide when a fullscreen app is active (X11)")
        self.fullscreen_hide_chk.set_active(config.auto_hide_on_fullscreen)
        grid.attach(self.fullscreen_hide_chk, 0, row, 2, 1)
        row += 1

        self.battery_chk = Gtk.CheckButton(label="Battery awareness (drowsy ≤20%, sparkle on charge)")
        self.battery_chk.set_active(config.battery_awareness_enabled)
        grid.attach(self.battery_chk, 0, row, 2, 1)
        row += 1

        self.remember_pos_chk = Gtk.CheckButton(label="Remember dragged position")
        self.remember_pos_chk.set_active(config.remember_position)
        grid.attach(self.remember_pos_chk, 0, row, 1, 1)
        home_btn = Gtk.Button(label="Reset to Home")
        home_btn.connect("clicked", lambda _b: self._on_reset_home())
        grid.attach(home_btn, 1, row, 1, 1)
        return grid

    def _build_wellness_tab(self, config: PetConfig) -> Gtk.Widget:
        grid = self._new_grid()
        row = 0

        self.reminders_chk = Gtk.CheckButton(label="Enable water reminders")
        self.reminders_chk.set_active(config.reminders_enabled)
        grid.attach(self.reminders_chk, 0, row, 2, 1)
        row += 1

        self.interval_spin = Gtk.SpinButton.new_with_range(5, 180, 1)
        self.interval_spin.set_value(config.reminder_interval_min)
        row = self._add_row(grid, row, "Water interval (min)", self.interval_spin)

        self.snooze_spin = Gtk.SpinButton.new_with_range(1, 60, 1)
        self.snooze_spin.set_value(config.reminder_snooze_min)
        row = self._add_row(grid, row, "Snooze (min)", self.snooze_spin)

        self.goal_spin = Gtk.SpinButton.new_with_range(1, 24, 1)
        self.goal_spin.set_value(config.daily_water_goal)
        row = self._add_row(grid, row, "Daily goal (cups)", self.goal_spin)

        self.cup_ml_spin = Gtk.SpinButton.new_with_range(50, 1000, 1)
        self.cup_ml_spin.set_value(config.cup_size_ml)
        row = self._add_row(grid, row, "Cup size (ml)", self.cup_ml_spin)

        self.schedule_chk = Gtk.CheckButton(label="Water schedule (HH:MM)")
        self.schedule_chk.set_active(config.water_schedule_enabled)
        sched_box = Gtk.Box(spacing=6)
        self.water_start_entry = Gtk.Entry(width_chars=5)
        self.water_start_entry.set_text(config.water_start_time)
        self.water_end_entry = Gtk.Entry(width_chars=5)
        self.water_end_entry.set_text(config.water_end_time)
        sched_box.pack_start(self.water_start_entry, True, True, 0)
        sched_box.pack_start(Gtk.Label(label="to"), False, False, 0)
        sched_box.pack_start(self.water_end_entry, True, True, 0)
        grid.attach(self.schedule_chk, 0, row, 1, 1)
        grid.attach(sched_box, 1, row, 1, 1)
        row += 1

        self.lunch_chk = Gtk.CheckButton(label="Skip lunch break (HH:MM)")
        self.lunch_chk.set_active(config.lunch_break_enabled)
        lunch_box = Gtk.Box(spacing=6)
        self.lunch_start_entry = Gtk.Entry(width_chars=5)
        self.lunch_start_entry.set_text(config.lunch_start_time)
        self.lunch_end_entry = Gtk.Entry(width_chars=5)
        self.lunch_end_entry.set_text(config.lunch_end_time)
        lunch_box.pack_start(self.lunch_start_entry, True, True, 0)
        lunch_box.pack_start(Gtk.Label(label="to"), False, False, 0)
        lunch_box.pack_start(self.lunch_end_entry, True, True, 0)
        grid.attach(self.lunch_chk, 0, row, 1, 1)
        grid.attach(lunch_box, 1, row, 1, 1)
        row += 1

        self._sched_hint_lbl = Gtk.Label(xalign=0)
        self._update_schedule_hint()
        grid.attach(self._sched_hint_lbl, 0, row, 2, 1)
        row += 1
        for w in (
            self.goal_spin,
            self.cup_ml_spin,
            self.schedule_chk,
            self.lunch_chk,
            self.water_start_entry,
            self.water_end_entry,
            self.lunch_start_entry,
            self.lunch_end_entry,
        ):
            sig = "toggled" if isinstance(w, Gtk.CheckButton) else ("value-changed" if isinstance(w, Gtk.SpinButton) else "changed")
            w.connect(sig, lambda *_a: self._update_schedule_hint())

        self.post_focus_nudge_chk = Gtk.CheckButton(label="Nudge for water after a Focus session ends")
        self.post_focus_nudge_chk.set_active(config.post_focus_water_nudge)
        grid.attach(self.post_focus_nudge_chk, 0, row, 2, 1)
        row += 1

        self.water_msg_entry = Gtk.Entry(placeholder_text="Default: Time for water!")
        self.water_msg_entry.set_text(config.custom_water_message)
        row = self._add_row(grid, row, "Water message", self.water_msg_entry)

        self.break_chk = Gtk.CheckButton(label="Enable stretch / eye-break reminders")
        self.break_chk.set_active(config.break_reminders_enabled)
        grid.attach(self.break_chk, 0, row, 2, 1)
        row += 1

        self.break_interval_spin = Gtk.SpinButton.new_with_range(10, 180, 5)
        self.break_interval_spin.set_value(config.break_interval_min)
        row = self._add_row(grid, row, "Break interval (min)", self.break_interval_spin)

        self.break_msg_entry = Gtk.Entry(placeholder_text="Rotate built-in tips")
        self.break_msg_entry.set_text(config.custom_break_message)
        row = self._add_row(grid, row, "Break message", self.break_msg_entry)

        self.quiet_chk = Gtk.CheckButton(label="Quiet hours (pause scheduled reminders)")
        self.quiet_chk.set_active(config.quiet_hours_enabled)
        grid.attach(self.quiet_chk, 0, row, 2, 1)
        row += 1

        qh_box = Gtk.Box(spacing=6)
        self.quiet_start_spin = Gtk.SpinButton.new_with_range(0, 23, 1)
        self.quiet_start_spin.set_value(config.quiet_start_hour)
        self.quiet_end_spin = Gtk.SpinButton.new_with_range(0, 23, 1)
        self.quiet_end_spin.set_value(config.quiet_end_hour)
        qh_box.pack_start(self.quiet_start_spin, True, True, 0)
        qh_box.pack_start(Gtk.Label(label="to"), False, False, 0)
        qh_box.pack_start(self.quiet_end_spin, True, True, 0)
        row = self._add_row(grid, row, "Quiet hours (0–23)", qh_box)

        self._stats_lbl = Gtk.Label(xalign=0)
        self._refresh_stats_label()
        grid.attach(self._stats_lbl, 0, row, 2, 1)
        row += 1

        self._chart = _HydrationChart(config, self._handle_chart_adjust)
        grid.attach(self._chart, 0, row, 2, 1)
        row += 1

        btn_row = Gtk.Box(spacing=6)
        minus_btn = Gtk.Button(label="\u2212 1 Cup")
        minus_btn.connect("clicked", lambda _b: self._handle_today_delta(-1))
        plus_btn = Gtk.Button(label="+ 1 Cup")
        plus_btn.connect("clicked", lambda _b: self._handle_today_delta(1))
        summary_btn = Gtk.Button(label="Summary")
        summary_btn.connect("clicked", self._handle_weekly_summary)
        export_btn = Gtk.Button(label="CSV")
        export_btn.connect("clicked", self._handle_export_csv)
        reset_btn = Gtk.Button(label="Reset")
        reset_btn.connect("clicked", self._handle_reset_water)
        for btn in (minus_btn, plus_btn, summary_btn, export_btn, reset_btn):
            btn_row.pack_start(btn, True, True, 0)
        grid.attach(btn_row, 0, row, 2, 1)
        return grid

    def _build_system_tab(self, config: PetConfig) -> Gtk.Widget:
        grid = self._new_grid()
        row = 0

        self.sound_chk = Gtk.CheckButton(label="Enable sound effects")
        self.sound_chk.set_active(config.sounds_enabled)
        grid.attach(self.sound_chk, 0, row, 2, 1)
        row += 1

        self.volume_adj = Gtk.Adjustment(value=config.volume, lower=0, upper=100, step_increment=5)
        volume_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.volume_adj)
        volume_widget.set_digits(0)
        volume_widget.set_hexpand(True)
        row = self._add_row(grid, row, "Volume (%)", volume_widget)

        self.monitor_combo = Gtk.ComboBoxText()
        self.monitor_combo.append("primary", "Primary Monitor")
        if len(self._monitors) > 1:
            self.monitor_combo.append("all", "All Monitors (patrol across)")
        for idx, mon in enumerate(self._monitors):
            self.monitor_combo.append(str(idx), mon.label)
        self.monitor_combo.set_active_id(config.monitor_mode)
        if self.monitor_combo.get_active_id() is None:
            self.monitor_combo.set_active_id("primary")
        row = self._add_row(grid, row, "Active monitor", self.monitor_combo)

        self.hk_toggle = self._make_hotkey_combo(config.hotkey_toggle)
        row = self._add_row(grid, row, "Hide / Show hotkey", self.hk_toggle)

        self.hk_water = self._make_hotkey_combo(config.hotkey_log_water)
        row = self._add_row(grid, row, "Log water hotkey", self.hk_water)

        self.hk_focus = self._make_hotkey_combo(config.hotkey_focus)
        row = self._add_row(grid, row, "Focus timer hotkey", self.hk_focus)

        self.hk_toss = self._make_hotkey_combo(config.hotkey_toss_ball)
        row = self._add_row(grid, row, "Fetch ball hotkey", self.hk_toss)

        self.hk_ghost = self._make_hotkey_combo(config.hotkey_ghost)
        row = self._add_row(grid, row, "Ghost Mode hotkey", self.hk_ghost)

        self.printscreen_chk = Gtk.CheckButton(label="Auto-hide on Print Screen")
        self.printscreen_chk.set_active(config.auto_hide_on_printscreen)
        grid.attach(self.printscreen_chk, 0, row, 2, 1)
        row += 1

        self.autostart_chk = Gtk.CheckButton(label="Launch automatically on login")
        self.autostart_chk.set_active(is_autostart_enabled())
        grid.attach(self.autostart_chk, 0, row, 2, 1)
        row += 1

        tips_btn = Gtk.Button(label="Replay Quick Tips Tour")
        tips_btn.connect("clicked", lambda _b: (self._on_replay_tips(), self.destroy()))
        grid.attach(tips_btn, 0, row, 2, 1)
        return grid

    def _update_schedule_hint(self) -> None:
        tmp = self._config.copy()
        tmp.daily_water_goal = int(self.goal_spin.get_value())
        tmp.cup_size_ml = int(self.cup_ml_spin.get_value())
        tmp.water_schedule_enabled = self.schedule_chk.get_active()
        tmp.water_start_time = self.water_start_entry.get_text()
        tmp.water_end_time = self.water_end_entry.get_text()
        tmp.lunch_break_enabled = self.lunch_chk.get_active()
        tmp.lunch_start_time = self.lunch_start_entry.get_text()
        tmp.lunch_end_time = self.lunch_end_entry.get_text()
        tmp.sanitize()
        vol = tmp.format_volume_ml(tmp.daily_water_goal)
        if tmp.water_schedule_enabled:
            active = tmp.active_water_minutes()
            rec = tmp.recommended_water_interval_min()
            self._sched_hint_lbl.set_markup(
                f"<small>{active} min active → every <b>{rec} min</b> for {tmp.daily_water_goal} cups ({vol})</small>"
            )
        else:
            self._sched_hint_lbl.set_markup(
                f"<small>Daily target: {tmp.daily_water_goal} cups ({vol})</small>"
            )

    def _refresh_stats_label(self) -> None:
        streak = self._config.current_streak()
        best = self._config.best_streak()
        vol = self._config.format_volume_ml(self._config.water_count_today)
        life = self._config.lifetime_cups()
        foc = self._config.lifetime_focus_minutes
        self._stats_lbl.set_markup(
            f"<b>Last 7 days</b>  ·  Today: {self._config.water_count_today}/{self._config.daily_water_goal} ({vol})  ·  Streak: {streak}d (best {best}d)\n"
            f"<small>Lifetime: {life} cups  ·  {foc} min focused</small>"
        )

    def _handle_chart_adjust(self, date_str: str, new_cups: int) -> None:
        self._on_adjust_water_day(date_str, new_cups)
        self._refresh_stats_label()
        self._chart.refresh(self._config)

    def _handle_today_delta(self, delta: int) -> None:
        new_val = max(0, self._config.water_count_today + delta)
        self._on_adjust_water_day(self._config.water_date, new_val)
        self._refresh_stats_label()
        self._chart.refresh(self._config)

    def _load_into_widgets(self, cfg: PetConfig) -> None:
        self.style_combo.set_active_id(cfg.pet_style)
        self._set_selected_theme(cfg.theme)
        self.outfit_combo.set_active_id(cfg.outfit)
        self.tilakam_chk.set_active(cfg.show_tilakam)
        self.jewelry_chk.set_active(cfg.show_jewelry)
        self.scale_adj.set_value(cfg.draw_scale)
        self.opacity_adj.set_value(int(round(cfg.opacity * 100)))
        self.speed_adj.set_value(cfg.walk_speed)
        self.bottom_margin_spin.set_value(cfg.bottom_margin)
        self.quick_bar_chk.set_active(cfg.quick_bar_enabled)
        self.snap_chk.set_active(cfg.snap_to_edges)
        self.auto_sleep_chk.set_active(cfg.auto_sleep_enabled)
        self.auto_sleep_spin.set_value(cfg.auto_sleep_min)
        self.music_vibe_chk.set_active(cfg.music_vibe_enabled)
        self.fullscreen_hide_chk.set_active(cfg.auto_hide_on_fullscreen)
        self.battery_chk.set_active(cfg.battery_awareness_enabled)
        self.remember_pos_chk.set_active(cfg.remember_position)
        self.printscreen_chk.set_active(cfg.auto_hide_on_printscreen)
        self.sound_chk.set_active(cfg.sounds_enabled)
        self.volume_adj.set_value(cfg.volume)
        self.monitor_combo.set_active_id(cfg.monitor_mode)
        self.hk_toggle.set_active_id(cfg.hotkey_toggle)
        self.hk_water.set_active_id(cfg.hotkey_log_water)
        self.hk_focus.set_active_id(cfg.hotkey_focus)
        self.hk_toss.set_active_id(cfg.hotkey_toss_ball)
        self.hk_ghost.set_active_id(cfg.hotkey_ghost)
        self.reminders_chk.set_active(cfg.reminders_enabled)
        self.interval_spin.set_value(cfg.reminder_interval_min)
        self.snooze_spin.set_value(cfg.reminder_snooze_min)
        self.goal_spin.set_value(cfg.daily_water_goal)
        self.cup_ml_spin.set_value(cfg.cup_size_ml)
        self.schedule_chk.set_active(cfg.water_schedule_enabled)
        self.water_start_entry.set_text(cfg.water_start_time)
        self.water_end_entry.set_text(cfg.water_end_time)
        self.lunch_chk.set_active(cfg.lunch_break_enabled)
        self.lunch_start_entry.set_text(cfg.lunch_start_time)
        self.lunch_end_entry.set_text(cfg.lunch_end_time)
        self._update_schedule_hint()
        self.post_focus_nudge_chk.set_active(cfg.post_focus_water_nudge)
        self.water_msg_entry.set_text(cfg.custom_water_message)
        self.break_chk.set_active(cfg.break_reminders_enabled)
        self.break_interval_spin.set_value(cfg.break_interval_min)
        self.break_msg_entry.set_text(cfg.custom_break_message)
        self.quiet_chk.set_active(cfg.quiet_hours_enabled)
        self.quiet_start_spin.set_value(cfg.quiet_start_hour)
        self.quiet_end_spin.set_value(cfg.quiet_end_hour)
        self._chart.refresh(cfg)
        self._sync_live_preview()

    def _collect_config(self) -> PetConfig:
        updated = self._config.copy()
        updated.pet_style = self.style_combo.get_active_id() or "photo"
        updated.theme = self._get_selected_theme()
        updated.outfit = self.outfit_combo.get_active_id() or "auto"
        updated.show_tilakam = self.tilakam_chk.get_active()
        updated.show_jewelry = self.jewelry_chk.get_active()
        updated.draw_scale = round(self.scale_adj.get_value(), 2)
        updated.opacity = round(self.opacity_adj.get_value() / 100.0, 2)
        updated.walk_speed = round(self.speed_adj.get_value(), 2)
        updated.bottom_margin = int(self.bottom_margin_spin.get_value())
        updated.quick_bar_enabled = self.quick_bar_chk.get_active()
        updated.snap_to_edges = self.snap_chk.get_active()
        updated.auto_sleep_enabled = self.auto_sleep_chk.get_active()
        updated.auto_sleep_min = int(self.auto_sleep_spin.get_value())
        updated.music_vibe_enabled = self.music_vibe_chk.get_active()
        updated.auto_hide_on_fullscreen = self.fullscreen_hide_chk.get_active()
        updated.battery_awareness_enabled = self.battery_chk.get_active()
        updated.remember_position = self.remember_pos_chk.get_active()
        updated.auto_hide_on_printscreen = self.printscreen_chk.get_active()
        updated.sounds_enabled = self.sound_chk.get_active()
        updated.volume = int(round(self.volume_adj.get_value()))
        updated.monitor_mode = self.monitor_combo.get_active_id() or "primary"
        updated.hotkey_toggle = self.hk_toggle.get_active_id() or ""
        updated.hotkey_log_water = self.hk_water.get_active_id() or ""
        updated.hotkey_focus = self.hk_focus.get_active_id() or ""
        updated.hotkey_toss_ball = self.hk_toss.get_active_id() or ""
        updated.hotkey_ghost = self.hk_ghost.get_active_id() or ""
        updated.reminders_enabled = self.reminders_chk.get_active()
        updated.reminder_interval_min = int(self.interval_spin.get_value())
        updated.reminder_snooze_min = int(self.snooze_spin.get_value())
        updated.daily_water_goal = int(self.goal_spin.get_value())
        updated.cup_size_ml = int(self.cup_ml_spin.get_value())
        updated.water_schedule_enabled = self.schedule_chk.get_active()
        updated.water_start_time = self.water_start_entry.get_text()
        updated.water_end_time = self.water_end_entry.get_text()
        updated.lunch_break_enabled = self.lunch_chk.get_active()
        updated.lunch_start_time = self.lunch_start_entry.get_text()
        updated.lunch_end_time = self.lunch_end_entry.get_text()
        updated.post_focus_water_nudge = self.post_focus_nudge_chk.get_active()
        updated.custom_water_message = self.water_msg_entry.get_text()
        updated.break_reminders_enabled = self.break_chk.get_active()
        updated.break_interval_min = int(self.break_interval_spin.get_value())
        updated.custom_break_message = self.break_msg_entry.get_text()
        updated.quiet_hours_enabled = self.quiet_chk.get_active()
        updated.quiet_start_hour = int(self.quiet_start_spin.get_value())
        updated.quiet_end_hour = int(self.quiet_end_spin.get_value())
        updated.sanitize()
        return updated

    def _handle_weekly_summary(self, _btn: Gtk.Button) -> None:
        text = self._on_weekly_summary()
        info = Gtk.MessageDialog(
            parent=self,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text="Weekly Hydration Summary",
        )
        info.format_secondary_text(text)
        info.connect("response", lambda d, _r: d.destroy())
        info.show_all()

    def _handle_export_csv(self, _btn: Gtk.Button) -> None:
        chooser = Gtk.FileChooserDialog(
            title="Export Hydration History CSV",
            parent=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        chooser.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_SAVE, Gtk.ResponseType.ACCEPT,
        )
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name("elephant_hydration_history.csv")

        def on_resp(dlg: Gtk.FileChooserDialog, resp: int) -> None:
            if resp == Gtk.ResponseType.ACCEPT:
                path = dlg.get_filename()
                if path:
                    self._config.export_history_csv(path)
            dlg.destroy()

        chooser.connect("response", on_resp)
        chooser.show_all()

    def _handle_reset_water(self, _btn: Gtk.Button) -> None:
        self._on_reset_water()
        self._refresh_stats_label()
        self._chart.refresh(self._config)

    def _handle_response(self, _dlg: Gtk.Dialog, response: int) -> None:
        if response == Gtk.ResponseType.APPLY:
            self._config = self._collect_config()
            set_autostart(self.autostart_chk.get_active())
            self._on_apply(self._config)
            self.destroy()
        elif response == Gtk.ResponseType.REJECT:
            defaults = PetConfig(
                pet_xp=self._config.pet_xp,
                lifetime_focus_minutes=self._config.lifetime_focus_minutes,
                water_count_today=self._config.water_count_today,
                water_date=self._config.water_date,
                water_history=dict(self._config.water_history),
                last_x=self._config.last_x,
                last_y=self._config.last_y,
                onboarding_done=self._config.onboarding_done,
            )
            self._load_into_widgets(defaults)
        else:
            self.destroy()
