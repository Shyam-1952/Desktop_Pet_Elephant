"""Non-blocking GTK3 Preferences dialog for live desktop pet tuning."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from .config import PetConfig


class PreferencesDialog(Gtk.Dialog):
    """Compact settings window that updates and saves PetConfig cleanly."""

    def __init__(
        self,
        config: PetConfig,
        on_apply: Callable[[PetConfig], None],
        on_reset_water: Callable[[], None],
        on_close: Callable[[], None],
    ) -> None:
        super().__init__(title="Desktop Elephant — Preferences", flags=0)
        self.set_default_size(390, -1)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_keep_above(True)

        self._config = config
        self._on_apply = on_apply
        self._on_reset_water = on_reset_water
        self._on_close_cb = on_close

        self.add_button("Restore Defaults", Gtk.ResponseType.REJECT)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.add_button("Save", Gtk.ResponseType.APPLY)

        box = self.get_content_area()
        box.set_border_width(14)
        box.set_spacing(10)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        box.add(grid)
        row = 0

        def add_section(title: str) -> None:
            nonlocal row
            lbl = Gtk.Label(xalign=0)
            lbl.set_markup(f"<b>{title}</b>")
            lbl.set_margin_top(6 if row > 0 else 0)
            grid.attach(lbl, 0, row, 2, 1)
            row += 1

        def add_row(label: str, widget: Gtk.Widget) -> None:
            nonlocal row
            lbl = Gtk.Label(label=label, xalign=0)
            grid.attach(lbl, 0, row, 1, 1)
            grid.attach(widget, 1, row, 1, 1)
            row += 1

        # Appearance & movement
        add_section("Appearance & Movement")
        self.scale_adj = Gtk.Adjustment(value=config.draw_scale, lower=1.0, upper=3.0, step_increment=0.1)
        scale_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.scale_adj)
        scale_widget.set_digits(1)
        scale_widget.set_hexpand(True)
        add_row("Size scale (x)", scale_widget)

        self.speed_adj = Gtk.Adjustment(value=config.walk_speed, lower=0.25, upper=2.5, step_increment=0.05)
        speed_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.speed_adj)
        speed_widget.set_digits(2)
        speed_widget.set_hexpand(True)
        add_row("Walk speed", speed_widget)

        self.remember_pos_chk = Gtk.CheckButton(label="Remember dragged position")
        self.remember_pos_chk.set_active(config.remember_position)
        grid.attach(self.remember_pos_chk, 0, row, 2, 1)
        row += 1

        self.printscreen_chk = Gtk.CheckButton(label="Auto-hide on Print Screen")
        self.printscreen_chk.set_active(config.auto_hide_on_printscreen)
        grid.attach(self.printscreen_chk, 0, row, 2, 1)
        row += 1

        # Audio
        add_section("Sound")
        self.sound_chk = Gtk.CheckButton(label="Enable sound effects")
        self.sound_chk.set_active(config.sounds_enabled)
        grid.attach(self.sound_chk, 0, row, 2, 1)
        row += 1

        self.volume_adj = Gtk.Adjustment(value=config.volume, lower=0, upper=100, step_increment=5)
        volume_widget = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.volume_adj)
        volume_widget.set_digits(0)
        volume_widget.set_hexpand(True)
        add_row("Volume (%)", volume_widget)

        # Water reminders
        add_section("Water Reminders")
        self.reminders_chk = Gtk.CheckButton(label="Enable scheduled water reminders")
        self.reminders_chk.set_active(config.reminders_enabled)
        grid.attach(self.reminders_chk, 0, row, 2, 1)
        row += 1

        self.interval_spin = Gtk.SpinButton.new_with_range(5, 180, 5)
        self.interval_spin.set_value(config.reminder_interval_min)
        add_row("Interval (minutes)", self.interval_spin)

        self.snooze_spin = Gtk.SpinButton.new_with_range(1, 60, 1)
        self.snooze_spin.set_value(config.reminder_snooze_min)
        add_row("Snooze (minutes)", self.snooze_spin)

        self.goal_spin = Gtk.SpinButton.new_with_range(1, 24, 1)
        self.goal_spin.set_value(config.daily_water_goal)
        add_row("Daily goal (cups)", self.goal_spin)

        reset_btn = Gtk.Button(label=f"Reset Today's Count ({config.water_count_today} cups)")
        reset_btn.connect("clicked", self._handle_reset_water)
        self._reset_btn = reset_btn
        grid.attach(reset_btn, 0, row, 2, 1)
        row += 1

        self.connect("response", self._handle_response)
        self.connect("destroy", lambda w: self._on_close_cb())

    def _load_into_widgets(self, cfg: PetConfig) -> None:
        self.scale_adj.set_value(cfg.draw_scale)
        self.speed_adj.set_value(cfg.walk_speed)
        self.remember_pos_chk.set_active(cfg.remember_position)
        self.printscreen_chk.set_active(cfg.auto_hide_on_printscreen)
        self.sound_chk.set_active(cfg.sounds_enabled)
        self.volume_adj.set_value(cfg.volume)
        self.reminders_chk.set_active(cfg.reminders_enabled)
        self.interval_spin.set_value(cfg.reminder_interval_min)
        self.snooze_spin.set_value(cfg.reminder_snooze_min)
        self.goal_spin.set_value(cfg.daily_water_goal)

    def _collect_config(self) -> PetConfig:
        updated = self._config.copy()
        updated.draw_scale = round(self.scale_adj.get_value(), 2)
        updated.walk_speed = round(self.speed_adj.get_value(), 2)
        updated.remember_position = self.remember_pos_chk.get_active()
        updated.auto_hide_on_printscreen = self.printscreen_chk.get_active()
        updated.sounds_enabled = self.sound_chk.get_active()
        updated.volume = int(round(self.volume_adj.get_value()))
        updated.reminders_enabled = self.reminders_chk.get_active()
        updated.reminder_interval_min = int(self.interval_spin.get_value())
        updated.reminder_snooze_min = int(self.snooze_spin.get_value())
        updated.daily_water_goal = int(self.goal_spin.get_value())
        updated.sanitize()
        return updated

    def _handle_reset_water(self, _btn: Gtk.Button) -> None:
        self._on_reset_water()
        self._reset_btn.set_label("Reset Today's Count (0 cups)")

    def _handle_response(self, _dlg: Gtk.Dialog, response: int) -> None:
        if response == Gtk.ResponseType.APPLY:
            self._config = self._collect_config()
            self._on_apply(self._config)
            self.destroy()
        elif response == Gtk.ResponseType.REJECT:
            defaults = PetConfig(
                water_count_today=self._config.water_count_today,
                water_date=self._config.water_date,
                last_x=self._config.last_x,
                last_y=self._config.last_y,
            )
            self._load_into_widgets(defaults)
        else:
            self.destroy()
