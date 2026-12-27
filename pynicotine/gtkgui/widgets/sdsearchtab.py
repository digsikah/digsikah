# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The tab of an open search: the search text, its number of results, smaller and in grey, and its ✕. All of them always
show, as in the tabs of Windows, so nothing hides or moves when the pointer goes over the row."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.widgets.iconnotebook import TabLabel
from pynicotine.gtkgui.widgets.theme import add_css_class


class SearchTabLabel(TabLabel):

    MAX_CHARS = 26

    def __init__(self, label, full_text=None, **kwargs):

        self.name = (full_text or label).strip()
        self.max_chars = None

        self.count_label = Gtk.Label(valign=Gtk.Align.CENTER, single_line_mode=True, visible=False)
        # Digits of one width: the number grows while results arrive, and the tabs after it shouldn't shake
        attributes = Pango.AttrList()
        attributes.insert(Pango.attr_font_features_new("tnum=1"))
        self.count_label.set_attributes(attributes)
        add_css_class(self.count_label, "sd-search-tab-count")

        super().__init__(label, None, **kwargs)
        # Cut from the start: the row fits its tabs only once it's shown, and until then a very long text would make the
        # whole window wider
        self.set_max_chars(self.MAX_CHARS)

    def _add_close_button(self):

        if self.count_label.get_parent() is None:
            self.container.append(self.count_label)

        super()._add_close_button()

    def set_max_chars(self, max_chars):
        """Cuts a long search text. The whole text is then in the tooltip."""

        self.max_chars = max_chars
        is_cut = max_chars is not None and len(self.name) > max_chars
        self.label.set_text(self.name[:max_chars - 1].rstrip() + "…" if is_cut else self.name)
        self.set_tooltip_text(self.name if is_cut else None)

    def set_name_and_count(self, name, count_text):

        if self.count_label.get_text() != count_text:
            self.count_label.set_text(count_text)
            self.count_label.set_visible(bool(count_text))

        if self.name != name:
            self.name = name
            self.set_max_chars(self.max_chars)

    def get_text(self):
        """The whole text, for the menu of tabs."""

        count_text = self.count_label.get_text()
        return f"{self.name}  {count_text}" if count_text else self.name
