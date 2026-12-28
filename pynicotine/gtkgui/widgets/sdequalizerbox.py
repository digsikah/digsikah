# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the equalizer button of the player opens: on or off, a few sounds ready to choose, and the four bands."""

from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.widgets.sdboard import ignore_wheel
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdequalizer import CUSTOM
from pynicotine.sdequalizer import MAX_GAIN

SCALE_HEIGHT = 136
TRACK_WIDTH = 4


class GainFill(Gtk.Widget):
    """Over the bar of a band, from its middle, which is 0, to where it is: up, louder; down, softer."""

    __gtype_name__ = "DigsikahGainFill"

    def __init__(self, scale):

        super().__init__(can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.scale = scale
        add_css_class(self, "sd-gain-fill")
        scale.connect("value-changed", lambda *_args: self.queue_draw())

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        area = self.scale.get_range_rect()
        _is_ok, origin = self.scale.compute_point(self, Graphene.Point())
        middle = origin.y + area.y + area.height / 2
        center = origin.x + area.x + area.width / 2
        start, end = (origin.y + place for place in self.scale.get_slider_range())
        ui_scale = get_ui_scale()
        color = self.get_color()

        # Up to the thumb, not over it
        top, bottom = (end, middle) if end < middle else (middle, start)

        if bottom > top:
            width = TRACK_WIDTH * ui_scale
            snapshot.append_color(color, Graphene.Rect().init(center - width / 2, top, width, bottom - top))

        if not start < middle < end:
            # Where the 0 is
            color.alpha *= 0.6

            for side in (-1, 1):
                left = center + side * 8 * ui_scale - 2 * ui_scale
                snapshot.append_color(color, Graphene.Rect().init(left, middle - ui_scale / 2, 4 * ui_scale, ui_scale))


class EqualizerPopover(Gtk.Popover):

    __gtype_name__ = "DigsikahEqualizerPopover"

    def __init__(self, player):

        super().__init__(has_arrow=False, position=Gtk.PositionType.TOP, halign=Gtk.Align.END)
        self.player = player
        self._is_updating = False
        self.presets = (("bass", _("More bass")), ("flat", _("Normal")), ("treble", _("More treble")),
                        ("voice", _("Voice")), (CUSTOM, _("Custom")))
        add_css_class(self, "sd-equalizer")

        title = new_label(_("Equalizer"), css_classes=("sd-player-title",), hexpand=True)
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        set_name(self.switch, _("Equalizer"))
        self.switch.connect("notify::active", self._on_switched)
        header = Gtk.Box(spacing=12)
        header.append(title)
        header.append(self.switch)

        self.dropdown = create_dropdown([label for _preset, label in self.presets], halign=Gtk.Align.START)
        set_name(self.dropdown, _("Sound"))
        self.dropdown.connect("notify::selected", self._on_preset_selected)

        self.scales = []
        self.bands = Gtk.Box(homogeneous=True, spacing=8)

        for name in (_("Bass"), _("Mids"), _("Vocals"), _("Treble")):
            scale = Gtk.Scale(orientation=Gtk.Orientation.VERTICAL, inverted=True, draw_value=False, has_origin=False,
                              height_request=SCALE_HEIGHT, adjustment=Gtk.Adjustment(
                                  lower=-MAX_GAIN, upper=MAX_GAIN, step_increment=1, page_increment=3))
            ignore_wheel(scale)
            set_name(scale, name)
            scale.connect("value-changed", self._on_gain_changed)
            self.scales.append(scale)
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            overlay = Gtk.Overlay(child=scale, halign=Gtk.Align.CENTER)
            overlay.add_overlay(GainFill(scale))
            column.append(overlay)
            column.append(new_label(name, css_classes=("sd-t2", "sd-small"), xalign=0.5, ellipsize=False))
            self.bands.append(column)

        self.failing_label = new_label(_("This song can't go through the equalizer. It sounds as it is."),
                                       css_classes=("sd-t2", "sd-small"), wrap=True)
        self.failing_label.set_max_width_chars(28)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        for widget in (header, self.dropdown, self.bands, self.failing_label):
            box.append(widget)

        self.set_child(box)
        self.connect("show", self.update)
        self.update()

    def update(self, *_args):

        is_on, preset, gains = self.player.get_equalizer()
        self._is_updating = True
        self.switch.set_active(is_on)
        self.dropdown.set_selected([name for name, _label in self.presets].index(preset))

        for scale, gain in zip(self.scales, gains):
            scale.set_value(gain)

        self.dropdown.set_sensitive(is_on)
        self.bands.set_sensitive(is_on)
        self.failing_label.set_visible(self.player.is_equalizer_failing())
        self._is_updating = False

    def _on_switched(self, *_args):
        if not self._is_updating:
            self.player.set_equalizer(is_on=self.switch.get_active())
            self.update()

    def _on_preset_selected(self, *_args):

        if self._is_updating:
            return

        preset = self.presets[self.dropdown.get_selected()][0]

        if preset == CUSTOM:
            # From what you were hearing, to change it from there
            self.player.set_equalizer(gains=[scale.get_value() for scale in self.scales])
        else:
            self.player.set_equalizer(preset=preset)

        self.update()

    def _on_gain_changed(self, *_args):
        if not self._is_updating:
            self.player.set_equalizer(gains=[round(scale.get_value()) for scale in self.scales])
            self._is_updating = True
            self.dropdown.set_selected(len(self.presets) - 1)
            self._is_updating = False
