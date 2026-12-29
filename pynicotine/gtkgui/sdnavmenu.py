# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings and Help in a narrow window, like Windows' NavigationView in LeftMinimal mode (the Windows Settings app
in half a screen): under COLLAPSE_WIDTH the list of sections on the left goes behind a "☰ Section" button over the
page, and opens from it; the page takes the whole width."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import set_margin_unscaled


class NavMenu:

    # Effective px of the window, like the Chat
    COLLAPSE_WIDTH = 800
    SLACK = 32

    def __init__(self, content, nav, list_box):

        self.content = content
        self.nav = nav
        self.list_box = list_box
        self.is_collapsed = False
        self.expand_at = 0

        self.title_label = Gtk.Label(ellipsize=3)  # Pango.EllipsizeMode.END
        button_content = Gtk.Box(spacing=8)
        button_content.append(Gtk.Image(icon_name="open-menu-symbolic"))
        button_content.append(self.title_label)
        self.popover = Gtk.Popover(has_arrow=False)
        add_css_class(self.popover, "sd-nav-menu-popover")
        self.button = Gtk.MenuButton(child=button_content, popover=self.popover, halign=Gtk.Align.START,
                                     always_show_arrow=False)
        add_css_class(self.button, "flat")
        add_css_class(self.button, "sd-nav-menu-button")

        self.row = Gtk.Box(visible=False, margin_start=EDGE, margin_end=EDGE, margin_top=GAP)
        self.row.append(self.button)

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.widget.append(self.row)
        self.widget.append(content)

        list_box.connect("row-selected", self.on_row_selected)
        list_box.connect("row-activated", lambda *_args: self.popover.popdown())
        on_every_frame(self.widget, self.on_tick)

    def on_tick(self, *_args):

        root = self.widget.get_root()
        width = root.get_width() if root is not None else 0

        if width > 0:
            limit = round(self.COLLAPSE_WIDTH * get_ui_scale())

            if not self.is_collapsed:
                # Narrower than the limit, or made as narrow as the page allows beside the list (Settings,
                # with its wide controls, can't get under the limit with the list on screen)
                content_width = self.content.get_width()
                is_squeezed = 0 < content_width <= self.content.measure(Gtk.Orientation.HORIZONTAL, -1)[0] + 1

                if width < limit or is_squeezed:
                    self.expand_at = max(limit, width + round(self.SLACK * get_ui_scale()))
                    self.set_collapsed(True)

            elif width >= self.expand_at:
                self.set_collapsed(False)

        return True

    def set_collapsed(self, is_collapsed):

        self.is_collapsed = is_collapsed
        if self.popover.get_child() is self.nav:
            self.popover.set_child(None)

        elif self.nav.get_parent() is not None:
            self.nav.get_parent().remove(self.nav)

        if not hasattr(self, "nav_margins"):
            self.nav_margins = (self.nav.get_margin_start(), self.nav.get_margin_end(), self.nav.get_margin_top(),
                                self.nav.get_margin_bottom())

        # In the menu, the flyout's own padding and 8 px; beside the page, the usual space around a section
        inner = round(8 * get_ui_scale())
        margins = (inner,) * 4 if is_collapsed else self.nav_margins

        for side, value in zip(("start", "end", "top", "bottom"), margins):
            set_margin_unscaled(self.nav, side, value)

        if is_collapsed:
            self.popover.set_child(self.nav)
        else:
            self.content.prepend(self.nav)

        self.row.set_visible(is_collapsed)
        self.on_row_selected()

    def on_row_selected(self, *_args):

        row = self.list_box.get_selected_row()
        self.title_label.set_label(_get_first_label(row) if row is not None else "")

        if self.is_collapsed:
            self.popover.popdown()


def _get_first_label(widget):

    child = widget.get_first_child()

    while child is not None:
        if isinstance(child, Gtk.Label):
            return child.get_label()

        text = _get_first_label(child)

        if text:
            return text

        child = child.get_next_sibling()

    return ""
