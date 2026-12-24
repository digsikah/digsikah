# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pick a color, like the ColorPicker of WinUI: a square with every hue from left to right and paler towards the bottom,
a bar for how bright it is, and the code. GTK's own picker has its square on its side, and thin sharp pieces."""

import colorsys
import re

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class

HEX_REGEX = re.compile(r"#?([0-9a-fA-F]{6})")
KEYS = {
    Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, 1), Gdk.KEY_Down: (0, -1),
    Gdk.KEY_KP_Left: (-1, 0), Gdk.KEY_KP_Right: (1, 0), Gdk.KEY_KP_Up: (0, 1), Gdk.KEY_KP_Down: (0, -1)
}


def parse_hex(text):
    """#rrggbb in lower case, or None. The # can be missing."""

    match = HEX_REGEX.fullmatch(text.strip())
    return f"#{match.group(1).lower()}" if match else None


def hex_to_hsv(color_hex):
    return colorsys.rgb_to_hsv(*(int(color_hex[index:index + 2], 16) / 255 for index in (1, 3, 5)))


def hsv_to_hex(hue, saturation, value):
    return "#" + "".join(f"{round(channel * 255):02x}" for channel in colorsys.hsv_to_rgb(hue, saturation, value))


def _create_texture(width, height, colors):

    pixels = bytes(round(channel * 255) for color in colors for channel in color)
    return Gdk.MemoryTexture.new(width, height, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(pixels), width * 4)


class ColorSpectrum(Gtk.Widget):
    """Hue from left to right, and saturation from the bottom to the top."""

    __gtype_name__ = "SdColorSpectrum"
    __gsignals__ = {"picked": (GObject.SignalFlags.RUN_LAST, None, ())}

    THUMB_SIZE = 16
    RADIUS = 4

    def __init__(self, **kwargs):

        super().__init__(focusable=True, accessible_role=Gtk.AccessibleRole.GROUP, **kwargs)
        add_css_class(self, "sd-color-spectrum")
        self.hue = self.saturation = 0.0
        self.value = 1.0

        # Two strips that the graphics card stretches: the hues, and white over them
        self._hues = _create_texture(361, 1, [(*colorsys.hsv_to_rgb(hue / 360, 1, 1), 1) for hue in range(361)])
        self._whites = _create_texture(1, 256, [(1, 1, 1, row / 255) for row in range(256)])

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self.on_drag_begin)
        drag.connect("drag-update", self.on_drag_update)
        self.add_controller(drag)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key_pressed)
        self.add_controller(keys)

    def set_color(self, hue, saturation, value):
        self.hue, self.saturation, self.value = hue, saturation, value
        self.queue_draw()

    def _pick(self, hue, saturation):

        self.hue = min(max(hue, 0), 1)
        self.saturation = min(max(saturation, 0), 1)
        self.queue_draw()
        self.emit("picked")

    def _pick_position(self, pos_x, pos_y):
        self._pick(pos_x / max(self.get_width(), 1), 1 - pos_y / max(self.get_height(), 1))

    def on_drag_begin(self, _gesture, pos_x, pos_y):
        self.grab_focus()
        self._pick_position(pos_x, pos_y)

    def on_drag_update(self, gesture, offset_x, offset_y):

        is_active, start_x, start_y = gesture.get_start_point()

        if is_active:
            self._pick_position(start_x + offset_x, start_y + offset_y)

    def on_key_pressed(self, _controller, keyval, _keycode, state):

        if keyval not in KEYS:
            return False

        # With Ctrl in big steps, as in WinUI
        step = 0.1 if state & Gdk.ModifierType.CONTROL_MASK else 0.01
        horizontal, vertical = KEYS[keyval]
        self._pick(self.hue + horizontal * step, self.saturation + vertical * step)
        return True

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        width, height, scale = self.get_width(), self.get_height(), get_ui_scale()
        bounds = Graphene.Rect().init(0, 0, width, height)
        rounded = Gsk.RoundedRect()
        rounded.init_from_rect(bounds, self.RADIUS * scale)

        snapshot.push_rounded_clip(rounded)
        snapshot.append_texture(self._hues, bounds)
        snapshot.append_texture(self._whites, bounds)
        snapshot.pop()

        # The thumb stays whole at the edges
        size = self.THUMB_SIZE * scale
        pos_x = min(max(self.hue * width, size / 2), width - size / 2)
        pos_y = min(max((1 - self.saturation) * height, size / 2), height - size / 2)

        for inset, color in ((0, "rgba(0, 0, 0, 0.45)"), (scale, "#ffffff"),
                             (3 * scale, hsv_to_hex(self.hue, self.saturation, self.value))):
            rgba = Gdk.RGBA()
            rgba.parse(color)
            side = size - 2 * inset
            circle_bounds = Graphene.Rect().init(pos_x - side / 2, pos_y - side / 2, side, side)
            circle = Gsk.RoundedRect()
            circle.init_from_rect(circle_bounds, side / 2)
            snapshot.push_rounded_clip(circle)
            snapshot.append_color(rgba, circle_bounds)
            snapshot.pop()


class ScreenColorPicker:
    """The eyedropper: a color from anywhere on the screen. GTK can do it on Windows, but only offers it as a button
    inside its own color chooser, so a hidden chooser is kept for that button."""

    ICON_NAME = "color-select-symbolic"

    def __init__(self, callback):

        self.callback = callback
        self.widget = Gtk.ColorChooserWidget(show_editor=True, use_alpha=False, visible=False)
        self.button = self._find_button(self.widget)
        self.widget.connect("notify::rgba", self.on_picked)
        self.is_picking = False

    def _find_button(self, widget):

        child = widget.get_first_child()

        while child is not None:
            if isinstance(child, Gtk.Button) and child.get_icon_name() == self.ICON_NAME:
                return child

            button = self._find_button(child)

            if button is not None:
                return button

            child = child.get_next_sibling()

        return None

    def is_available(self):
        return self.button is not None and self.button.get_visible()

    def pick(self):

        if not self.is_available():
            # Pressed with no way to pick from the screen, GTK's button ends the program
            return

        self.is_picking = True
        self.button.emit("clicked")

    def on_picked(self, *_args):

        if not self.is_picking:
            return

        rgba = self.widget.get_rgba()
        self.callback("#" + "".join(
            f"{round(channel * 255):02x}" for channel in (rgba.red, rgba.green, rgba.blue)))


class ColorPicker:

    WIDTH = 352
    HEIGHT = 176

    def __init__(self, color_hex, changed_callback):

        self.color_hex = color_hex
        self.hue, self.saturation, self.value = hex_to_hsv(color_hex)
        self.changed_callback = changed_callback
        self.is_updating = False

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        self.spectrum = ColorSpectrum(width_request=self.WIDTH, height_request=self.HEIGHT)
        self.spectrum.update_property([Gtk.AccessibleProperty.LABEL], [_("Hue and saturation")])
        self.spectrum.connect("picked", self.on_spectrum_picked)
        self.widget.append(self.spectrum)

        self.value_scale = Gtk.Scale(
            adjustment=Gtk.Adjustment(lower=0, upper=100, step_increment=1, page_increment=10), draw_value=False)
        add_css_class(self.value_scale, "sd-color-value")
        self.value_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Brightness")])
        self.value_scale.connect("value-changed", self.on_value_changed)
        self.widget.append(self.value_scale)

        row = Gtk.Box(spacing=8)
        self.swatch = Gtk.Box(width_request=32, height_request=32)
        add_css_class(self.swatch, "sd-color-swatch")
        row.append(self.swatch)

        self.entry = Gtk.Entry(max_length=7, width_chars=9, max_width_chars=9, activates_default=True,
                               tooltip_text=_("Color code, such as #2A9D8F"))
        self.entry.connect("changed", self.on_entry_changed)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", self.on_entry_leave)
        self.entry.add_controller(focus)
        row.append(self.entry)

        self.screen_picker = ScreenColorPicker(self.set_color)
        self.widget.append(self.screen_picker.widget)
        self.eyedropper_button = Gtk.Button(
            icon_name="sd-eyedropper-symbolic", tooltip_text=_("Pick a color from the screen"),
            visible=self.screen_picker.is_available())
        add_css_class(self.eyedropper_button, "sd-color-eyedropper")
        self.eyedropper_button.connect("clicked", lambda *_args: self.screen_picker.pick())
        row.append(self.eyedropper_button)
        self.widget.append(row)

        # The colors of the pieces change with the one picked
        self.provider = Gtk.CssProvider()
        self._provider_display = self.widget.get_display()
        Gtk.StyleContext.add_provider_for_display(  # pylint: disable=no-member
            self._provider_display, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
        self._update(self.entry)

    def destroy(self):
        Gtk.StyleContext.remove_provider_for_display(  # pylint: disable=no-member
            self._provider_display, self.provider)

    def set_color(self, color_hex, source=None):

        hue, saturation, self.value = hex_to_hsv(color_hex)

        # Black has no hue and grey has none either: the thumb stays where it was
        if self.value:
            self.saturation = saturation

            if saturation:
                self.hue = hue

        self.color_hex = color_hex
        self._update(source)

    def _set_hsv(self, source):
        self.color_hex = hsv_to_hex(self.hue, self.saturation, self.value)
        self._update(source)

    def _update(self, source=None):

        self.is_updating = True
        self.spectrum.set_color(self.hue, self.saturation, self.value)
        self.spectrum.update_property([Gtk.AccessibleProperty.DESCRIPTION], [self.color_hex.upper()])

        if source is not self.value_scale:
            self.value_scale.set_value(self.value * 100)

        if source is not self.entry or not self.entry.get_text():
            self.entry.set_text(self.color_hex.upper())

        remove_css_class(self.entry, "error")
        self.provider.load_from_string(
            f".sd-color-swatch {{ background-color: {self.color_hex}; }} "
            f"scale.sd-color-value > trough {{ background-image: linear-gradient(to right, #000000, "
            f"{hsv_to_hex(self.hue, self.saturation, 1)}); }} "
            f"scale.sd-color-value > trough > slider {{ background-color: {self.color_hex}; }}")
        self.is_updating = False
        self.changed_callback(self.color_hex)

    def on_spectrum_picked(self, *_args):
        self.hue, self.saturation = self.spectrum.hue, self.spectrum.saturation

        if not self.value:
            # From black, every place of the square would still be black
            self.value = 1.0

        self._set_hsv(self.spectrum)

    def on_value_changed(self, scale):

        if not self.is_updating:
            self.value = scale.get_value() / 100
            self._set_hsv(scale)

    def on_entry_changed(self, entry):

        if self.is_updating:
            return

        color_hex = parse_hex(entry.get_text())

        if color_hex is not None:
            self.set_color(color_hex, source=entry)

    def on_entry_leave(self, *_args):
        """What isn't a color goes back to the last one that was."""

        if parse_hex(self.entry.get_text()) != self.color_hex or not self.entry.get_text().startswith("#"):
            self._update()
