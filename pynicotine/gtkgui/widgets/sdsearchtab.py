# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The tab of an open search: the search text and, smaller and in grey, its number of results. The open search also has
its ✕ after the number. On the others, the ✕ takes the place of the number under the pointer. Both share one place, as
wide as the widest of them, so no tab changes size when the pointer goes over the row."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.widgets.iconnotebook import TabLabel
from pynicotine.gtkgui.widgets.theme import add_css_class


class SearchTabLabel(TabLabel):

    MAX_CHARS = 26

    def __init__(self, label, full_text=None, **kwargs):

        self.name = (full_text or label).strip()
        self.max_chars = None
        self.is_current = self.is_hovered = False

        self.count_label = Gtk.Label(xalign=1, valign=Gtk.Align.CENTER, single_line_mode=True)
        self.open_count_label = Gtk.Label(valign=Gtk.Align.CENTER, single_line_mode=True, visible=False)
        # Digits of one width: the number grows while results arrive, and the tabs after it shouldn't shake
        attributes = Pango.AttrList()
        attributes.insert(Pango.attr_font_features_new("tnum=1"))

        for count_label in (self.count_label, self.open_count_label):
            count_label.set_attributes(attributes)
            add_css_class(count_label, "sd-search-tab-count")

        self.end_stack = Gtk.Stack(valign=Gtk.Align.CENTER)
        self.end_stack.add_child(self.count_label)

        super().__init__(label, None, **kwargs)
        # Cut from the start: the row fits its tabs only once it's shown, and until then a very long text would make the
        # whole window wider
        self.set_max_chars(self.MAX_CHARS)

        # The pointer over the whole tab, not only over its text
        self.container.connect("notify::parent", self._on_parent)

    def _on_parent(self, container, _param):

        tab_widget = container.get_parent()

        if tab_widget is None:
            return

        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_hover, True)
        motion.connect("leave", self._on_hover, False)
        tab_widget.add_controller(motion)

    def _on_hover(self, *args):

        if self.__dict__:
            # Not closed meanwhile
            self.is_hovered = args[-1]
            self._update_end()

    def _add_close_button(self):

        if self.end_stack.get_parent() is None:
            self.container.append(self.open_count_label)
            self.container.append(self.end_stack)

        if self.close_button is not None:
            return

        super()._add_close_button()

        if self.close_button is not None:
            self.container.remove(self.close_button)
            self.close_button.set_halign(Gtk.Align.END)
            self.end_stack.add_child(self.close_button)

        self._update_end()

    def _remove_close_button(self):

        if self.close_button is not None:
            self.end_stack.set_visible_child(self.count_label)
            self.end_stack.remove(self.close_button)
            self.close_button = None
            self._update_end()

    def _update_end(self):

        shows_close = self.close_button is not None and (self.is_current or self.is_hovered)
        has_count = bool(self.count_label.get_text())
        self.open_count_label.set_visible(shows_close and self.is_current and has_count)
        self.end_stack.set_visible(self.close_button is not None or has_count)
        # On the open search the place is only for the ✕
        self.end_stack.set_hhomogeneous(not self.is_current)
        self.end_stack.set_visible_child(self.close_button if shows_close else self.count_label)

    def set_current(self, is_current):
        self.is_current = is_current
        self._update_end()

    def set_max_chars(self, max_chars):
        """Cuts a long search text. The whole text is then in the tooltip."""

        self.max_chars = max_chars
        is_cut = max_chars is not None and len(self.name) > max_chars
        self.label.set_text(self.name[:max_chars - 1].rstrip() + "…" if is_cut else self.name)
        self.set_tooltip_text(self.name if is_cut else None)

    def set_name_and_count(self, name, count_text):

        if self.count_label.get_text() != count_text:
            self.count_label.set_text(count_text)
            self.open_count_label.set_text(count_text)
            self._update_end()

        if self.name != name:
            self.name = name
            self.set_max_chars(self.max_chars)

    def get_text(self):
        """The whole text, for the menu of tabs."""

        count_text = self.count_label.get_text()
        return f"{self.name}  {count_text}" if count_text else self.name
