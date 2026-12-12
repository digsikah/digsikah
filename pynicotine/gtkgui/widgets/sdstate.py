# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-403: one way to say «there's nothing here», «wait» and «it didn't work» in every section.

Empty: icon, title, text and, if the main action isn't in sight, a button (D-332).
Waiting: Windows' progress ring (an indeterminate ProgressRing) in place of the icon, a title ending
in «…» and what is being waited for.
Error: a warning icon, what happened, what may be the cause, and «Try again» when trying again can help."""

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class


class StateView:

    def __init__(self, icon_name="sd-search-symbolic"):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER,
                              halign=Gtk.Align.CENTER, hexpand=True, vexpand=True, margin_top=32, margin_bottom=32,
                              margin_start=24, margin_end=24)
        add_css_class(self.widget, "sd-state")
        self.icon_name = icon_name
        self.icon = Gtk.Image(icon_name=icon_name)
        add_css_class(self.icon, "sd-empty-icon")
        self.spinner = Gtk.Spinner(visible=False, halign=Gtk.Align.CENTER)
        add_css_class(self.spinner, "sd-state-spinner")
        self.title = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        add_css_class(self.title, "sd-empty-title")
        self.text = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=50)
        add_css_class(self.text, "sd-empty-text")
        self.button = Gtk.Button(visible=False, halign=Gtk.Align.CENTER, margin_top=4)
        self.button.connect("clicked", self._on_button_clicked)
        self._callback = None

        for widget in (self.icon, self.spinner, self.title, self.text, self.button):
            self.widget.append(widget)

    def _set(self, icon_name, waiting, title, text, button_label, callback, is_error=False):

        self.icon.set_visible(not waiting)
        self.icon.set_from_icon_name(icon_name or self.icon_name)
        self.spinner.set_visible(waiting)
        self.spinner.set_spinning(waiting)
        self.title.set_text(title)
        self.text.set_text(text or "")
        self.text.set_visible(bool(text))
        self._callback = callback
        self.button.set_visible(callback is not None)

        if button_label:
            self.button.set_label(button_label)

        if is_error:
            add_css_class(self.widget, "sd-state-error")
        else:
            self.widget.remove_css_class("sd-state-error")

    def show_empty(self, title, text="", icon_name=None, button_label=None, callback=None):
        self._set(icon_name, False, title, text, button_label, callback)

    def show_waiting(self, title, text=""):
        self._set(None, True, title, text, None, None)

    def show_error(self, title, text="", retry_callback=None):
        self._set("dialog-warning-symbolic", False, title, text, _("Try again"), retry_callback, is_error=True)

    def _on_button_clicked(self, *_args):

        if self._callback is not None:
            self._callback()
