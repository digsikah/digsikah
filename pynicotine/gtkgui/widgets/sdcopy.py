# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Copying says it worked (D-450), as the CopyButton of PowerToys: a copy button shows ✓ «Copied» for a moment,
and a copy from a menu (name, link, path…) shows a small «Copied» note above the status bar."""

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.theme import add_css_class

SHOW_TIME = 1500  # ms


def _copied_box():

    box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
    box.append(Gtk.Image(icon_name="sd-checkmark-symbolic"))
    box.append(Gtk.Label(label=_("Copied")))
    return box


def copy_with_button(button, text):
    """Copies the text and turns the button into ✓ «Copied» for a moment, keeping its width."""

    clipboard.copy_text(text, notify=False)

    if getattr(button, "sd_copy_timer", None):
        GLib.source_remove(button.sd_copy_timer)
    else:
        button.sd_copy_child = button.get_child()
        button.set_size_request(button.get_width(), -1)
        button.set_child(_copied_box())

    def restore():
        button.set_child(button.sd_copy_child)
        button.set_size_request(-1, -1)
        button.sd_copy_timer = None
        return False

    button.sd_copy_timer = GLib.timeout_add(SHOW_TIME, restore)


class CopiedToast:
    """The «Copied» note above the status bar, after a copy from a menu."""

    def __init__(self, anchor):

        self.anchor = anchor
        self.timer_id = None
        self.popover = Gtk.Popover(child=_copied_box(), autohide=False, has_arrow=False, can_focus=False,
                                   can_target=False, position=Gtk.PositionType.TOP)
        add_css_class(self.popover, "sd-copied-toast")
        self.popover.set_parent(anchor)
        clipboard.add_copy_listener(self.show)

    def show(self):

        if not self.anchor.get_mapped():
            return

        if self.timer_id:
            GLib.source_remove(self.timer_id)

        # Centred above the status bar
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = self.anchor.get_width() // 2, 0, 1, 1
        self.popover.set_pointing_to(rectangle)
        self.popover.popup()
        self.timer_id = GLib.timeout_add(SHOW_TIME, self.hide)

    def hide(self):
        self.timer_id = None
        self.popover.popdown()
        return False

    def destroy(self):

        if self.timer_id:
            GLib.source_remove(self.timer_id)

        self.popover.unparent()
