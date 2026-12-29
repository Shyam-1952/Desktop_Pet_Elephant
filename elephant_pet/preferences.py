"""Tabbed GTK3 Preferences dialog with XP, outfits, custom prompts, hotkeys, and CSV export."""

from __future__ import annotations

import datetime
import math
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from .autostart import is_autostart_enabled, set_autostart
from .config import PetConfig, VALID_HOTKEYS
from .constants import OUTFIT_LABELS, OUTFIT_UNLOCK_LEVEL, THEMES
from .monitors import MonitorBounds


class _HydrationChart(Gtk.DrawingArea):
    """Crisp Cairo 7-day bar chart showing cups drunk vs. daily goal."""

    def __init__(self, config: PetConfig) -> None:
        super().__init__()
        self._config = config
        self.set_size_request(360, 110)
        self.connect("draw", self._on_draw)

    def refresh(self, config: PetConfig) -> None:
        self._config = config
        self.queue_draw()

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        history = self._config.recent_history(days=7)
        goal = max(1, self._config.daily_water_goal)
        max_val = max(goal, max((c for _, c in history), default=0), 1)

        pad_l, pad_r, pad_t, pad_b = 14.0, 14.0, 18.0, 22.0
        chart_w = max(40.0, w - pad_l - pad_r)
        chart_h = max(30.0, h - pad_t - pad_b)

        cr.set_source_rgba(0.5, 0.54, 0.62, 0.12)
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
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)

        for idx, (d_str, count) in enumerate(history):
            bx = pad_l + idx * slot_w + (slot_w - bar_w) / 2.0
            bh = max(2.0, chart_h * (count / max_val)) if count > 0 else 2.0
            by = pad_t + chart_h - bh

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
                cr.set_source_rgba(0.25, 0.28, 0.34, 0.92)
                lbl = str(count)
                ext = cr.text_extents(lbl)
                cr.move_to(bx + (bar_w - ext.width) / 2.0 - ext.x_bearing, max(10.0, by - 3.0))
                cr.show_text(lbl)

            try:
                day_lbl = datetime.date.fromisoformat(d_str).strftime("%a")[:2]
            except ValueError:
                day_lbl = "?"
            cr.set_font_size(9.5)
            cr.set_source_rgba(0.40, 0.44, 0.52, 0.90)
            ext = cr.text_extents(day_lbl)
            cr.move_to(bx + (bar_w - ext.width) / 2.0 - ext.x_bearing, h - 7.0)
            cr.show_text(day_lbl)

        return False


class PreferencesDialog(Gtk.Dialog):
    """Compact tabbed settings dialog updating and saving PetConfig cleanly."""

    def __init__(
        self,
        config: PetConfig,
        monitors: list[MonitorBounds],
        on_apply: Callable[[PetConfig], None],
        on_reset_water: Callable[[], None],
        on_weekly_summary: Callable[[], str],
        on_close: Callable[[], None],
    ) -> None:
        super().__init__(title="Desktop Elephant — Preferences", flags=0)
        self.set_default_size(450, -1)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_keep_above(True)

        self._config = config
        self._monitors = monitors
        self._on_apply = on_apply
        self._on_reset_water = on_reset_water
        self._on_weekly_summary = on_weekly_summary
        self._on_close_cb = on_close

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

    def _build_look_tab(self, config: PetConfig) -> Gtk.Widget:
        grid = self._new_grid()
        row = 0

        # XP & Level bar
        lv = config.pet_level()
        into, need, frac = config.xp_progress()
        xp_text = f"Friendship Level {lv} (MAX)" if need == 0 else f"Friendship Level {lv}  ·  {into}/{need} XP"
        xp_bar = Gtk.ProgressBar(show_text=True, text=xp_text)
        xp_bar.set_fraction(frac)
        grid.attach(xp_bar, 0, row, 2, 1)
        row += 1

        self.theme_combo = Gtk.ComboBoxText()
        for key, pal in THEMES.items():
            self.theme_combo.append(key, pal.label)
        self.theme_combo.set_active_id(config.theme)
        self.theme_combo.set_hexpand(True)
        row = self._add_row(grid, row, "Color theme", self.theme_combo)

        self.outfit_combo = Gtk.ComboBoxText()
        for key, label in OUTFIT_LABELS.items():
            req = OUTFIT_UNLOCK_LEVEL.get(key, 1)
            display = label if config.pet_level() >= req else f"{label} (Lv. {req})"
            self.outfit_combo.append(key, display)
        self.outfit_combo.set_active_id(config.outfit)
        row = self._add_row(grid, row, "Outfit / accessory", self.outfit_combo)

        self.seasonal_chk = Gtk.CheckButton(label="Seasonal outfits in Auto mode (Dec Santa, Oct Witch)")
        self.seasonal_chk.set_active(config.seasonal_outfits)
        grid.attach(self.seasonal_chk, 0, row, 2, 1)
        row += 1

        self.scale_adj = Gtk.Adjustment(value=config.draw_scale, lower=1.0, upper=3.0, step_increment=0.1)
        scale_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.scale_adj)
        scale_widget.set_digits(1)
        scale_widget.set_hexpand(True)
        row = self._add_row(grid, row, "Size scale (x)", scale_widget)

        self.speed_adj = Gtk.Adjustment(value=config.walk_speed, lower=0.25, upper=2.5, step_increment=0.05)
        speed_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.speed_adj)
        speed_widget.set_digits(2)
        row = self._add_row(grid, row, "Walk speed", speed_widget)

        self.auto_sleep_chk = Gtk.CheckButton(label="Auto-sleep when desktop is idle")
        self.auto_sleep_chk.set_active(config.auto_sleep_enabled)
        grid.attach(self.auto_sleep_chk, 0, row, 2, 1)
        row += 1

        self.auto_sleep_spin = Gtk.SpinButton.new_with_range(1, 120, 1)
        self.auto_sleep_spin.set_value(config.auto_sleep_min)
        row = self._add_row(grid, row, "Idle sleep after (min)", self.auto_sleep_spin)

        self.music_vibe_chk = Gtk.CheckButton(label="Bob head when media is playing (MPRIS)")
        self.music_vibe_chk.set_active(config.music_vibe_enabled)
        grid.attach(self.music_vibe_chk, 0, row, 2, 1)
        row += 1

        self.remember_pos_chk = Gtk.CheckButton(label="Remember dragged position")
        self.remember_pos_chk.set_active(config.remember_position)
        grid.attach(self.remember_pos_chk, 0, row, 2, 1)
        return grid

    def _build_wellness_tab(self, config: PetConfig) -> Gtk.Widget:
        grid = self._new_grid()
        row = 0

        self.reminders_chk = Gtk.CheckButton(label="Enable water reminders")
        self.reminders_chk.set_active(config.reminders_enabled)
        grid.attach(self.reminders_chk, 0, row, 2, 1)
        row += 1

        self.interval_spin = Gtk.SpinButton.new_with_range(5, 180, 5)
        self.interval_spin.set_value(config.reminder_interval_min)
        row = self._add_row(grid, row, "Water interval (min)", self.interval_spin)

        self.snooze_spin = Gtk.SpinButton.new_with_range(1, 60, 1)
        self.snooze_spin.set_value(config.reminder_snooze_min)
        row = self._add_row(grid, row, "Snooze (min)", self.snooze_spin)

        self.goal_spin = Gtk.SpinButton.new_with_range(1, 24, 1)
        self.goal_spin.set_value(config.daily_water_goal)
        row = self._add_row(grid, row, "Daily goal (cups)", self.goal_spin)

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

        streak = config.current_streak()
        self._stats_lbl = Gtk.Label(xalign=0)
        self._stats_lbl.set_markup(
            f"<b>Last 7 days</b>  ·  Today: {config.water_count_today}/{config.daily_water_goal}  ·  Streak: {streak}d"
        )
        grid.attach(self._stats_lbl, 0, row, 2, 1)
        row += 1

        self._chart = _HydrationChart(config)
        grid.attach(self._chart, 0, row, 2, 1)
        row += 1

        btn_row = Gtk.Box(spacing=8)
        summary_btn = Gtk.Button(label="Weekly Summary")
        summary_btn.connect("clicked", self._handle_weekly_summary)
        export_btn = Gtk.Button(label="Export CSV")
        export_btn.connect("clicked", self._handle_export_csv)
        reset_btn = Gtk.Button(label=f"Reset Today ({config.water_count_today})")
        reset_btn.connect("clicked", self._handle_reset_water)
        self._reset_btn = reset_btn
        btn_row.pack_start(summary_btn, True, True, 0)
        btn_row.pack_start(export_btn, True, True, 0)
        btn_row.pack_start(reset_btn, True, True, 0)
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

        self.printscreen_chk = Gtk.CheckButton(label="Auto-hide on Print Screen")
        self.printscreen_chk.set_active(config.auto_hide_on_printscreen)
        grid.attach(self.printscreen_chk, 0, row, 2, 1)
        row += 1

        self.autostart_chk = Gtk.CheckButton(label="Launch automatically on login")
        self.autostart_chk.set_active(is_autostart_enabled())
        grid.attach(self.autostart_chk, 0, row, 2, 1)
        return grid

    def _load_into_widgets(self, cfg: PetConfig) -> None:
        self.theme_combo.set_active_id(cfg.theme)
        self.outfit_combo.set_active_id(cfg.outfit)
        self.seasonal_chk.set_active(cfg.seasonal_outfits)
        self.scale_adj.set_value(cfg.draw_scale)
        self.speed_adj.set_value(cfg.walk_speed)
        self.auto_sleep_chk.set_active(cfg.auto_sleep_enabled)
        self.auto_sleep_spin.set_value(cfg.auto_sleep_min)
        self.music_vibe_chk.set_active(cfg.music_vibe_enabled)
        self.remember_pos_chk.set_active(cfg.remember_position)
        self.printscreen_chk.set_active(cfg.auto_hide_on_printscreen)
        self.sound_chk.set_active(cfg.sounds_enabled)
        self.volume_adj.set_value(cfg.volume)
        self.monitor_combo.set_active_id(cfg.monitor_mode)
        self.hk_toggle.set_active_id(cfg.hotkey_toggle)
        self.hk_water.set_active_id(cfg.hotkey_log_water)
        self.hk_focus.set_active_id(cfg.hotkey_focus)
        self.hk_toss.set_active_id(cfg.hotkey_toss_ball)
        self.reminders_chk.set_active(cfg.reminders_enabled)
        self.interval_spin.set_value(cfg.reminder_interval_min)
        self.snooze_spin.set_value(cfg.reminder_snooze_min)
        self.goal_spin.set_value(cfg.daily_water_goal)
        self.water_msg_entry.set_text(cfg.custom_water_message)
        self.break_chk.set_active(cfg.break_reminders_enabled)
        self.break_interval_spin.set_value(cfg.break_interval_min)
        self.break_msg_entry.set_text(cfg.custom_break_message)
        self.quiet_chk.set_active(cfg.quiet_hours_enabled)
        self.quiet_start_spin.set_value(cfg.quiet_start_hour)
        self.quiet_end_spin.set_value(cfg.quiet_end_hour)
        self._chart.refresh(cfg)

    def _collect_config(self) -> PetConfig:
        updated = self._config.copy()
        updated.theme = self.theme_combo.get_active_id() or "classic"
        updated.outfit = self.outfit_combo.get_active_id() or "auto"
        updated.seasonal_outfits = self.seasonal_chk.get_active()
        updated.draw_scale = round(self.scale_adj.get_value(), 2)
        updated.walk_speed = round(self.speed_adj.get_value(), 2)
        updated.auto_sleep_enabled = self.auto_sleep_chk.get_active()
        updated.auto_sleep_min = int(self.auto_sleep_spin.get_value())
        updated.music_vibe_enabled = self.music_vibe_chk.get_active()
        updated.remember_position = self.remember_pos_chk.get_active()
        updated.auto_hide_on_printscreen = self.printscreen_chk.get_active()
        updated.sounds_enabled = self.sound_chk.get_active()
        updated.volume = int(round(self.volume_adj.get_value()))
        updated.monitor_mode = self.monitor_combo.get_active_id() or "primary"
        updated.hotkey_toggle = self.hk_toggle.get_active_id() or ""
        updated.hotkey_log_water = self.hk_water.get_active_id() or ""
        updated.hotkey_focus = self.hk_focus.get_active_id() or ""
        updated.hotkey_toss_ball = self.hk_toss.get_active_id() or ""
        updated.reminders_enabled = self.reminders_chk.get_active()
        updated.reminder_interval_min = int(self.interval_spin.get_value())
        updated.reminder_snooze_min = int(self.snooze_spin.get_value())
        updated.daily_water_goal = int(self.goal_spin.get_value())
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
        self._reset_btn.set_label("Reset Today (0)")
        self._stats_lbl.set_markup(
            f"<b>Last 7 days</b>  ·  Today: 0/{self._config.daily_water_goal}  ·  Streak: {self._config.current_streak()}d"
        )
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
                water_count_today=self._config.water_count_today,
                water_date=self._config.water_date,
                water_history=dict(self._config.water_history),
                last_x=self._config.last_x,
                last_y=self._config.last_y,
            )
            self._load_into_widgets(defaults)
        else:
            self.destroy()
