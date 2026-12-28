# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""One way to say "there's nothing here", "wait" and "it didn't work" in every section.

Empty: icon, title, text and, if the main action isn't in sight, a button.
Waiting: Windows' progress ring (an indeterminate ProgressRing) in place of the icon, a title ending in "..." and
what is being waited for. When what is coming is a list (Browse, Search results), grey rows that pulse in its
place, like the Shimmer of Dev Home, with the title and text under them.
Error: a warning icon, what happened, what may be the cause, and Try again when trying again can help.

Two sizes, by the box and not by the window, so the same screen is always the same: the main box of a page is large
(title of 20, text of 14); a list at the side, a pane, a flyout or a dialog, with little width, keeps 14 and 12."""

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdclamp import ShrinkableWidth
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import add_css_class


SKELETON_ROWS = 8
TWO_LINE_SKELETON_ROWS = 6
# Widths of the bars of each row (the first bar takes the rest of the row), so the rows don't look all the same
SKELETON_WIDTHS = ((0, 64, 48), (0, 80, 40), (0, 56, 48), (0, 72, 32))


def _create_skeleton():

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False, hexpand=True, margin_bottom=16)
    box.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)

    for row_index in range(SKELETON_ROWS):
        row = Gtk.Box(spacing=24, valign=Gtk.Align.CENTER, margin_start=12, margin_end=12)
        add_css_class(row, "sd-skeleton-row")
        add_css_class(row, f"sd-skeleton-d{row_index % 4}")

        for width in SKELETON_WIDTHS[row_index % len(SKELETON_WIDTHS)]:
            skel_bar = Gtk.Box(valign=Gtk.Align.CENTER)
            add_css_class(skel_bar, "sd-skeleton-bar")

            if width:
                skel_bar.set_size_request(width, -1)
                row.append(skel_bar)
                continue

            # The name column: long and short names, shorter in a narrow box so the other bars aren't cut
            name_width = (240, 320, 180, 280)[row_index % 4]
            row.append(ShrinkableWidth(skel_bar, name_width, name_width // 4))
            row.append(Gtk.Box(hexpand=True))

        # The grey rows don't set the window's minimum width: they took 640 px at 125 %, and the window got wider than a
        # 1366×768 screen while someone's list was on its way (Discover). In a narrow box the end of each row is cut
        # instead
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        box.append(shrinkable(row))

    return box


def _create_two_line_skeleton(has_square_pictures=False):
    """The grey rows of a list of two-line rows (Social's lists, sdlistdetail.two_line_row): a 32 px circle (people) or
    square (rooms), the name and the grey line under it, with the same height and margins as the real rows (a real row
    takes 58 px: 2 + 8 + 38 + 8 + 2).

    Six, not eight, so "Getting the list of rooms..." under them fits in the box at 1366×768."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False, hexpand=True, margin_bottom=16, margin_top=4)
    box.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)

    for row_index in range(TWO_LINE_SKELETON_ROWS):
        row = Gtk.Box(spacing=12, margin_start=16, margin_end=16, margin_top=13, margin_bottom=13)
        add_css_class(row, f"sd-skeleton-d{row_index % 4}")
        picture = Gtk.Box(valign=Gtk.Align.CENTER)
        picture.set_size_request(32, 32)
        add_css_class(picture, "sd-skeleton-bar")

        if not has_square_pictures:
            add_css_class(picture, "sd-skeleton-circle")

        row.append(picture)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)

        for width in ((120, 96, 140, 104)[row_index % 4], (200, 168, 220, 184)[row_index % 4]):
            skel_bar = Gtk.Box(halign=Gtk.Align.START)
            skel_bar.set_size_request(width, -1)
            add_css_class(skel_bar, "sd-skeleton-bar")
            texts.append(skel_bar)

        row.append(texts)
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        box.append(shrinkable(row))

    return box


class StateView:

    def __init__(self, icon_name="sd-search-symbolic", two_line_skeleton=False, is_large=False,
                 has_square_pictures=False):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER,
                              halign=Gtk.Align.CENTER, hexpand=True, vexpand=True, margin_top=32, margin_bottom=32,
                              margin_start=24, margin_end=24)
        add_css_class(self.widget, "sd-state")

        if is_large:
            add_css_class(self.widget, "sd-state-large")

        self.icon_name = icon_name
        self.icon = Gtk.Image(icon_name=icon_name)
        add_css_class(self.icon, "sd-empty-icon")
        self.spinner = Spinner("sd-state-spinner", visible=False, halign=Gtk.Align.CENTER)
        self.title = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        add_css_class(self.title, "sd-empty-title")
        self.text = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=50)
        add_css_class(self.text, "sd-empty-text")
        # A list of two-line rows waits with grey rows of its own shape, not a table's
        self.skeleton = _create_two_line_skeleton(has_square_pictures) if two_line_skeleton else _create_skeleton()
        self.button = Gtk.Button(visible=False, halign=Gtk.Align.CENTER, margin_top=4)
        self.button.connect("clicked", self._on_button_clicked)
        # Under the button, small: what may explain it, when we can't be sure
        self.note = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=50, margin_top=8,
                              visible=False)
        add_css_class(self.note, "sd-caption")
        add_css_class(self.note, "sd-t2")
        self._callback = None

        for widget in (self.skeleton, self.icon, self.spinner, self.title, readable_text(self.text, centred=True),
                       self.button, readable_text(self.note, centred=True)):
            self.widget.append(widget)

    def _set(self, icon_name, waiting, title, text, button_label, callback, is_error=False, skeleton=False,
             note=""):

        # The rows fill the list from the top; the rest of the states sit in the middle
        self.skeleton.set_visible(skeleton)
        self.widget.set_valign(Gtk.Align.START if skeleton else Gtk.Align.CENTER)
        self.widget.set_halign(Gtk.Align.FILL if skeleton else Gtk.Align.CENTER)
        self.widget.set_margin_top(4 if skeleton else 32)
        self.widget.set_margin_start(0 if skeleton else 24)
        self.widget.set_margin_end(0 if skeleton else 24)

        waiting_ring = waiting and not skeleton
        self.icon.set_visible(not waiting)
        self.icon.set_from_icon_name(icon_name or self.icon_name)
        self.spinner.set_visible(waiting_ring)
        self.spinner.set_spinning(waiting_ring)
        self.title.set_text(title)
        self.text.set_text(text or "")
        self.text.set_visible(bool(text))
        self.note.set_text(note)
        self.note.set_visible(bool(note))
        self._callback = callback
        self.button.set_visible(callback is not None)

        if button_label:
            self.button.set_label(button_label)

        self.button.remove_css_class("suggested-action")

        if is_error:
            add_css_class(self.widget, "sd-state-error")
        else:
            self.widget.remove_css_class("sd-state-error")

    def show_empty(self, title, text="", icon_name=None, button_label=None, callback=None, primary=False, note=""):
        """primary: the button is the thing to do here (accent), as "Save as wish" when a search finds nothing.
        note: a small line at the end."""

        self._set(icon_name, False, title, text, button_label, callback, note=note)

        if primary:
            add_css_class(self.button, "suggested-action")

    def show_waiting(self, title, text="", skeleton=False):
        self._set(None, True, title, text, None, None, skeleton=skeleton)

    def show_error(self, title, text="", retry_callback=None):
        self._set("dialog-warning-symbolic", False, title, text, _("Try again"), retry_callback, is_error=True)

    def _on_button_clicked(self, *_args):

        if self._callback is not None:
            self._callback()
