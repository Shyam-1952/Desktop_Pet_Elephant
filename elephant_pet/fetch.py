"""Transparent override-redirect bouncing ball window for cross-screen Fetch."""

from __future__ import annotations

import math

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk

BALL_WIN_SIZE = 34


class FetchBallWindow(Gtk.Window):
    """Tiny click-through bouncing beach ball that travels across the full monitor."""

    def __init__(self) -> None:
        super().__init__(type=Gtk.WindowType.POPUP)
        self.set_decorated(False)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_can_focus(False)
        self.set_app_paintable(True)
        self.set_resizable(False)
        self.set_default_size(BALL_WIN_SIZE, BALL_WIN_SIZE)
        self.set_size_request(BALL_WIN_SIZE, BALL_WIN_SIZE)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual and screen.is_composited():
            self.set_visual(visual)

        self.angle = 0.0
        self.connect("draw", self._on_draw)
        self.connect("map-event", self._on_map)

    def _on_map(self, _w: Gtk.Widget, _e) -> bool:
        win = self.get_window()
        if win is not None:
            try:
                # Fully click-through ball overlay
                win.input_shape_combine_region(cairo.Region(), 0, 0)
            except Exception:
                pass
        return False

    def sync_position(self, cx: float, cy: float, angle: float) -> None:
        self.angle = angle
        self.move(int(cx - BALL_WIN_SIZE / 2.0), int(cy - BALL_WIN_SIZE / 2.0))
        win = self.get_window()
        if win is not None:
            win.raise_()
        self.queue_draw()

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        c = BALL_WIN_SIZE / 2.0
        r = 12.0
        cr.save()
        cr.translate(c, c)
        cr.rotate(self.angle)

        grad = cairo.RadialGradient(-3.5, -4.0, 0, 0, 0, r * 1.4)
        grad.add_color_stop_rgb(0.0, 1.0, 0.58, 0.60)
        grad.add_color_stop_rgb(0.55, 0.96, 0.24, 0.34)
        grad.add_color_stop_rgb(1.0, 0.62, 0.09, 0.17)
        cr.set_source(grad)
        cr.new_path()
        cr.arc(0, 0, r, 0, 2 * math.pi)
        cr.fill()

        cr.set_source_rgba(1.0, 0.96, 0.85, 0.92)
        cr.set_line_width(2.4)
        cr.new_path()
        cr.arc(0, 0, r * 0.82, -0.5, 0.95)
        cr.stroke()

        cr.set_source_rgba(0.99, 0.84, 0.22, 0.96)
        cr.new_path()
        cr.arc(0, 0, 3.6, 0, 2 * math.pi)
        cr.fill()
        cr.restore()
        return False
