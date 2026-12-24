# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.theme import add_css_class


class ColorDialog(Dialog):
    """Pick any color. GTK's own window has other buttons, another title bar and a page of samples in front, so only
    its picker is used, inside a dialog like the rest."""

    def __init__(self, application, title, rgba, callback):

        self.callback = callback

        self.chooser = Gtk.ColorChooserWidget(show_editor=True, use_alpha=False, rgba=rgba)
        self._fill_width(self.chooser)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=8, margin_start=24, margin_end=24)
        body.append(self.chooser)

        use_button = Gtk.Button(label=_("Use this color"))
        add_css_class(use_button, "suggested-action")
        use_button.connect("clicked", self.on_use)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(title, body, (use_button, cancel_button)),
            default_button=use_button,
            title=title,
            width=400,
            resizable=False
        )
        sd_content_dialog_finish(self)

    def _fill_width(self, widget):
        """The picker is as wide as the dialog, instead of 300 px in the middle."""

        child = widget.get_first_child()

        while child is not None:
            if child.get_css_name() == "plane":
                while child is not self.chooser:
                    child.set_hexpand(True)
                    child.set_halign(Gtk.Align.FILL)
                    child.set_margin_start(0)
                    child.set_margin_end(0)
                    child = child.get_parent()

                return

            self._fill_width(child)
            child = child.get_next_sibling()

    def on_use(self, *_args):
        rgba = self.chooser.get_rgba()
        self.close()
        self.callback(rgba)
