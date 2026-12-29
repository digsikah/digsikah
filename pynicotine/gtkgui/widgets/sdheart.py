# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The heart of a song: filled, it's one of your favorites. In a row, the empty one is only seen under the pointer."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import add_css_class

ICON_SIZE = 16


class HeartButton(Gtk.Button):

    __gtype_name__ = "DigsikahHeartButton"

    def __init__(self, callback, is_in_row=True):
        """callback: called with a click. What changes then says it to the button, with set_on()."""

        self.image = Gtk.Image(pixel_size=ICON_SIZE)
        # With the keyboard, a row has it in its menu: Tab doesn't stop in each heart of a list
        super().__init__(child=self.image, valign=Gtk.Align.CENTER, focusable=not is_in_row, focus_on_click=False)
        self.is_on = None

        for css_class in ("sd-heart", "sd-row-heart") if is_in_row else ("sd-heart", "sd-icon-button"):
            add_css_class(self, css_class)

        self.connect("clicked", lambda *_args: callback())
        self.set_on(False)

    def set_on(self, is_on):

        if is_on == self.is_on:
            return

        self.is_on = is_on
        text = _("Remove from favorites") if is_on else _("Add to favorites")
        self.image.set_from_icon_name("sd-heart-filled-symbolic" if is_on else "sd-heart-symbolic")
        self.set_tooltip_text(text)
        set_name(self, text)
        set_css_class(self, "sd-on", is_on)
