# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search before searching (D-361): instead of an empty frame with a sentence in the middle, your last
searches as chips (one click searches again), your wishes at a glance and a line of search tips."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize

MAX_RECENT = 16
MAX_FOUND = 5


def _label(text="", css_classes=(), xalign=0, hexpand=False, wrap=False):

    label = Gtk.Label(label=text, xalign=xalign, hexpand=hexpand, wrap=wrap)

    if wrap:
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    else:
        label.set_ellipsize(Pango.EllipsizeMode.END)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


def _clear(box):

    child = box.get_first_child()

    while child is not None:
        next_child = child.get_next_sibling()
        box.remove(child)
        child = next_child


def _link(text, callback):

    button = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
    add_css_class(button, "flat")
    add_css_class(button, "sd-link")
    button.connect("clicked", callback)
    return button


class SearchHome:

    def __init__(self, searches):

        self.searches = searches
        self.window = searches.window

        scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True,
                                      visible=True)
        self.widget = scrolled

        # D-376: the whole card wide, the two blocks side by side, as Browse
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        add_css_class(content, "sd-browse-home")
        scrolled.set_child(content)

        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        header.append(_label(_("Search for an artist, a record or a song"), css_classes=("sd-browse-home-title",)))
        header.append(_label(_("Write what you're looking for above. Your last searches and your wishes are "
                               "here, one click away."), css_classes=("sd-t2",), wrap=True))
        content.append(header)

        # Last searches, as chips
        self.recent_card, recent_title_row = self._card(_("Recent Searches"))
        self.clear_button = _link(_("Clear"), self.on_clear_history)
        self.clear_button.set_tooltip_text(_("Forget your search history"))
        recent_title_row.append(self.clear_button)
        # One after the other, each as wide as its text (a FlowBox spread them out with gaps)
        from pynicotine.gtkgui.sddiscover import _create_wrap_box
        self.chips = _create_wrap_box()
        add_css_class(self.chips, "sd-search-home-chips")
        self.recent_card.append(self.chips)
        self.recent_empty = _label(css_classes=("sd-t2",), wrap=True)
        add_css_class(self.recent_empty, "sd-search-home-empty")
        self.recent_card.append(self.recent_empty)
        columns = Gtk.Box(spacing=GAP, homogeneous=True)
        content.append(columns)
        columns.append(self.recent_card)

        # Wishes at a glance, with the found ones first
        self.wishes_card, wishes_title_row = self._card(_("Wishes"))
        wishes_title_row.append(_link(_("Open Wishes"), self.on_open_wishes))
        self.wishes_summary = _label(css_classes=("sd-t2",), wrap=True)
        add_css_class(self.wishes_summary, "sd-search-home-empty")
        self.wishes_card.append(self.wishes_summary)
        self.found_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(self.found_list, "sd-browse-home-list")
        self.found_list.connect("row-activated", self.on_found_activated)
        self.wishes_card.append(self.found_list)
        columns.append(self.wishes_card)

        # How to search, in one line, as the ⓘ of the field
        tips = Gtk.Box(spacing=8)
        tips.append(Gtk.Image(icon_name="sd-info-symbolic", valign=Gtk.Align.START))
        tips.append(_label(
            _("How to search: \"exact phrase\" for words together, -word to leave a word out, *ord for part of a "
              "word. More in Help (F1)"), css_classes=("sd-t2",), wrap=True, hexpand=True))
        content.append(tips)

        scrolled.connect("map", self.refresh)

    @staticmethod
    def _card(title):

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(card, "sd-browse-home-card")

        title_row = Gtk.Box(spacing=8)
        title_row.append(_label(title, css_classes=("sd-profile-card-title",), hexpand=True))
        card.append(title_row)
        return card, title_row

    # Refresh #

    def refresh(self, *_args):
        self._refresh_recent()
        self._refresh_wishes()

    def _refresh_recent(self):

        _clear(self.chips)
        history_enabled = config.sections["searches"]["enable_history"]
        history = [str(term) for term in config.sections["searches"]["history"]][:MAX_RECENT] \
            if history_enabled else []

        for term in history:
            chip = Gtk.Box(spacing=0)
            add_css_class(chip, "sd-search-home-chip")

            search_button = Gtk.Button(tooltip_text=_("Search again"))
            search_button.set_child(_label(term))
            add_css_class(search_button, "flat")
            search_button.connect("clicked", self.on_search_again, term)
            chip.append(search_button)

            remove_button = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=_("Remove from History"),
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-search-home-chip-remove")
            remove_button.connect("clicked", self.on_remove_term, term)
            chip.append(remove_button)

            self.chips.append(chip)

        self.chips.set_visible(bool(history))
        self.clear_button.set_visible(bool(history))

        if not history_enabled:
            self.recent_empty.set_text(_("The search history is turned off. You can turn it on in Settings › "
                                         "Search."))
        else:
            self.recent_empty.set_text(_("Your searches will show up here, so you can repeat them with one click."))

        self.recent_empty.set_visible(not history)

    def _refresh_wishes(self):

        from pynicotine.sdwishes import FOUND
        from pynicotine.sdwishes import PENDING

        wishes_page = self.searches.wishes_page
        wishes = wishes_page.get_wishes() if wishes_page is not None else []
        found = [row for row in wishes if row["state"] == FOUND]
        num_pending = sum(1 for row in wishes if row["state"] == PENDING)

        while (child := self.found_list.get_row_at_index(0)) is not None:
            self.found_list.remove(child)

        if not wishes:
            summary = _("Note down the records you can't find. We'll keep searching for them every few minutes, "
                        "and tell you when they show up.")

        elif found:
            summary = ngettext("%(num)s wish found, waiting for you:", "%(num)s wishes found, waiting for you:",
                               len(found)) % {"num": humanize(len(found))}
        else:
            summary = ngettext("%(num)s wish still searched for. Nothing found yet.",
                               "%(num)s wishes still searched for. Nothing found yet.",
                               num_pending) % {"num": humanize(num_pending)}

        self.wishes_summary.set_text(summary)

        for row in found[:MAX_FOUND]:
            list_row = Gtk.ListBoxRow()
            list_row.sd_query = row["query"]
            box = Gtk.Box(spacing=8)
            icon = Gtk.Image(icon_name="sd-star-symbolic")
            add_css_class(icon, "sd-search-home-found")
            box.append(icon)
            box.append(_label(row["query"], hexpand=True))
            list_row.set_child(box)
            self.found_list.append(list_row)

        self.found_list.set_visible(bool(found))

    # Actions #

    def on_search_again(self, _button, term):
        self.window.search_entry.set_text(term)
        self.searches.on_search()

    def on_remove_term(self, _button, term):

        history = config.sections["searches"]["history"]

        if term in history:
            history.remove(term)
            config.write_configuration()

        self.searches.search_combobox.remove_id(term)
        self._refresh_recent()

    def on_clear_history(self, *_args):
        self.searches.clear_search_history()
        self._refresh_recent()

    def on_open_wishes(self, *_args):
        self.searches.show_wishes()

    def on_found_activated(self, _list_box, list_row):

        wishes_page = self.searches.wishes_page

        if wishes_page is None:
            return

        wishes_page.filter_chips["active"].set_active(True)
        wishes_page.selected_query = list_row.sd_query
        wishes_page.update_list()
        self.searches.show_wishes()
