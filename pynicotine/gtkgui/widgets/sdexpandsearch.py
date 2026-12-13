# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-503 (Víctor, 13-12): the fields that filter a list are only a 🔍 until you need them (expandable search,
as Windows' AutoSuggestBox does when its bar folds, and Outlook, Teams or File Explorer in a narrow window).

A click on the 🔍 or Ctrl+F opens the field and puts the cursor in it. It folds again when you leave it empty;
while it has text it stays open, so you don't forget the list is filtered. Esc empties and folds it."""

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class


class ExpandableSearch:

    def __init__(self, entry, child=None, tooltip_text=None, halign=Gtk.Align.END):
        """entry: the Gtk.SearchEntry. child: what holds it (an overlay with «Ctrl+F»…), if not the entry
        itself."""

        self.entry = entry
        self.widget = Gtk.Box(halign=halign, valign=Gtk.Align.CENTER, visible=True)
        add_css_class(self.widget, "sd-expand-search")

        self.button = Gtk.Button(icon_name="sd-search-symbolic", valign=Gtk.Align.CENTER, visible=True,
                                 tooltip_text=tooltip_text or entry.get_placeholder_text())
        add_css_class(self.button, "flat")
        add_css_class(self.button, "sd-icon-button")
        add_css_class(self.button, "sd-expand-search-button")
        self.button.connect("clicked", lambda *_args: self.expand())

        self.revealer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT,
                                     transition_duration=150, reveal_child=False, visible=True)
        self.revealer.set_child(child or entry)
        self.revealer.connect("notify::child-revealed", self.on_child_revealed)

        self.widget.append(self.button)
        self.widget.append(self.revealer)

        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self.on_focus_leave)
        entry.add_controller(focus_controller)
        entry.connect("stop-search", self.on_stop_search)
        entry.connect("notify::text", self.on_text_changed)

        if entry.get_text():
            self.expand(grab_focus=False)

    def is_expanded(self):
        return self.revealer.get_reveal_child()

    def expand(self, grab_focus=True):

        self.button.set_visible(False)
        self.revealer.set_reveal_child(True)

        if grab_focus:
            self.entry.grab_focus()

    def collapse(self):

        if not self.is_expanded():
            return

        had_focus = self.entry.has_focus() or self.entry.get_focus_child() is not None
        self.revealer.set_reveal_child(False)

        if had_focus:
            self.button.set_visible(True)
            self.button.grab_focus()

    def on_child_revealed(self, *_args):

        # Folded: the 🔍 comes back once the field has gone
        if not self.revealer.get_child_revealed() and not self.revealer.get_reveal_child():
            self.button.set_visible(True)

    def on_text_changed(self, *_args):

        # Text put by the program (a link, the last filter) opens the field, so the filter is never hidden
        if self.entry.get_text() and not self.is_expanded():
            self.expand(grab_focus=False)

    def on_focus_leave(self, *_args):

        if not self.entry.get_text():
            self.collapse()

    def on_stop_search(self, *_args):
        """Esc: empty and fold."""

        self.entry.set_text("")
        self.collapse()
