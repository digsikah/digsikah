# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search before searching (D-361): instead of an empty frame with a sentence in the middle, your last
searches as chips (one click searches again), your wishes at a glance and a line of search tips."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize

MAX_RECENT = 16
CONTENT_WIDTH = 720  # D-631: a search is short; 1000 px made the field too long to read (measure)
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

        # D-516 (Víctor, 13-12, option A): a column in the middle, as wide as Settings' cards, one card under the
        # other (it used to go from edge to edge and looked crude on a big screen)
        from pynicotine.gtkgui.widgets.sdclamp import Clamp  # pylint: disable=import-outside-toplevel

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        add_css_class(content, "sd-browse-home")
        add_css_class(content, "sd-search-home")
        scrolled.set_child(Clamp(content, CONTENT_WIDTH))

        # D-548: hero search. The search field, big, goes right under the title (search.py moves it here while
        # there are no searches, and back to the bar on top when you search); no «Type what you're looking for
        # above» any more
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        header.append(_label(_("Search for an artist, a record or a song"), css_classes=("sd-browse-home-title",)))
        self.hero_slot = Gtk.Box()
        add_css_class(self.hero_slot, "sd-hero-field")
        header.append(self.hero_slot)
        content.append(header)

        # Last searches, as chips
        self.recent_card, recent_title_row = self._card(_("Recent searches"))
        self.clear_button = _link(_("Clear"), self.on_clear_history)
        self.clear_button.set_tooltip_text(_("Forget your search history"))
        recent_title_row.prepend(Gtk.Image(icon_name="sd-history-symbolic"))
        recent_title_row.append(self.clear_button)
        # One after the other, each as wide as its text (a FlowBox spread them out with gaps)
        from pynicotine.gtkgui.sddiscover import _create_wrap_box
        self.chips = _create_wrap_box()
        add_css_class(self.chips, "sd-search-home-chips")
        self.recent_card.append(self.chips)
        self.recent_empty = _label(css_classes=("sd-t2",), wrap=True)
        add_css_class(self.recent_empty, "sd-search-home-empty")
        self.recent_card.append(self.recent_empty)
        content.append(self.recent_card)

        # Wishes at a glance, with the found ones first: a star in a soft circle, the summary and, with no wishes
        # yet, the button that starts one
        self.wishes_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(self.wishes_card, "sd-browse-home-card")
        add_css_class(self.wishes_card, "sd-search-home-card")
        wishes_row = Gtk.Box(spacing=16)
        add_css_class(wishes_row, "sd-search-home-wishes")
        wishes_texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True,
                               valign=Gtk.Align.CENTER)
        # D-548: a small star on the title's row, as the clock of «Recent searches» (no circle)
        wishes_title_row = Gtk.Box(spacing=8)
        wishes_title_row.append(Gtk.Image(icon_name="sd-star-symbolic"))
        wishes_title_row.append(_label(_("Wishes"), css_classes=("sd-profile-card-title",)))
        wishes_texts.append(wishes_title_row)
        self.wishes_summary = _label(css_classes=("sd-t2",), wrap=True)
        wishes_texts.append(self.wishes_summary)
        wishes_row.append(wishes_texts)
        self.add_wish_button = Gtk.Button(valign=Gtk.Align.CENTER)
        add_wish_content = Gtk.Box(spacing=8)
        add_wish_content.append(Gtk.Image(icon_name="sd-add-symbolic"))
        add_wish_content.append(Gtk.Label(label=_("Add your first wish")))
        self.add_wish_button.set_child(add_wish_content)
        self.add_wish_button.connect("clicked", self.on_add_wish)
        wishes_row.append(self.add_wish_button)
        self.open_wishes_button = _link(_("Open Wishes"), self.on_open_wishes)
        wishes_row.append(self.open_wishes_button)
        self.wishes_card.append(wishes_row)
        self.found_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(self.found_list, "sd-browse-home-list")
        self.found_list.connect("row-activated", self.on_found_activated)
        self.wishes_card.append(self.found_list)
        content.append(self.wishes_card)
        # D-632: the wishes go to their own pane beside the start of Search
        self.wishes_card.set_visible(not config.sections["souldigger"].get("search_home_side_wishes", True))

        # How to search, in one line, as the ⓘ of the field
        # D-516: small and grey, a hint and not a block
        tips = Gtk.Box(spacing=6)
        add_css_class(tips, "sd-search-home-tip")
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
        add_css_class(card, "sd-search-home-card")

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
            # D-516: a clock, as the recent searches of Windows' search; a soft ✕ that darkens on hover or focus
            search_content = Gtk.Box(spacing=6)
            search_content.append(Gtk.Image(icon_name="sd-history-symbolic"))
            search_content.append(_label(term))
            search_button.set_child(search_content)
            add_css_class(search_button, "flat")
            search_button.connect("clicked", self.on_search_again, term)
            chip.append(search_button)

            remove_button = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=_("Remove from history"),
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
            summary = _("Add the records you can't find. We'll keep searching for them every few minutes and let you "
                        "know when they show up.")

        elif found:
            summary = ngettext("%(num)s wish found, waiting for you:", "%(num)s wishes found, waiting for you:",
                               len(found)) % {"num": humanize(len(found))}
        else:
            summary = ngettext("Still searching for %(num)s wish. Nothing found yet.",
                               "Still searching for %(num)s wishes. Nothing found yet.",
                               num_pending) % {"num": humanize(num_pending)}

        self.wishes_summary.set_text(summary)
        self.add_wish_button.set_visible(not wishes)
        self.open_wishes_button.set_visible(bool(wishes))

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

    def on_add_wish(self, *_args):

        self.searches.show_wishes()
        wishes_page = self.searches.wishes_page

        if wishes_page is not None:
            wishes_page.add_entry.grab_focus()

    def on_found_activated(self, _list_box, list_row):

        wishes_page = self.searches.wishes_page

        if wishes_page is None:
            return

        wishes_page.filter_chips["active"].set_active(True)
        wishes_page.selected_query = list_row.sd_query
        wishes_page.update_list()
        self.searches.show_wishes()


class WishesSidePanel:
    """D-632: your wishes beside the start of Search, always in view, instead of a card
    under the field. A wish is a search that keeps looking: the field on the left and your wishes on the right.
    The whole list, with its filters, still opens from «Open all»."""

    WIDTH = 360  # as the side panes of Users and Wishes (D-632, D-633)
    MIN_WIDTH = 260  # in a narrow window it gives up some width before hiding (D-401, D-572)

    def __init__(self, searches):

        self.searches = searches
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, width_request=self.MIN_WIDTH, hexpand=False)
        add_css_class(box, "sd-wish-card")
        add_css_class(box, "sd-search-side-wishes")

        header = Gtk.Box(spacing=8)
        header.append(Gtk.Image(icon_name="sd-star-symbolic"))
        header.append(_label(_("Wishes"), css_classes=("sd-body-strong",), hexpand=True))
        header.append(_link(_("Open all"), lambda *_args: self.searches.show_wishes()))
        box.append(header)

        add_row = Gtk.Box(spacing=8)
        self.add_entry = Gtk.Entry(placeholder_text=_("New wish: artist, album or song"), hexpand=True,
                                   primary_icon_name="sd-star-symbolic")
        self.add_entry.connect("activate", self.on_add)
        add_row.append(self.add_entry)
        add_button = Gtk.Button(icon_name="sd-add-symbolic", tooltip_text=_("Add"))
        add_button.connect("clicked", self.on_add)
        add_row.append(add_button)
        box.append(add_row)

        self.wishes_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(self.wishes_list, "sd-wish-ideas")
        self.wishes_list.connect("row-activated", self.on_wish_activated)
        box.append(self.wishes_list)
        self.wishes_empty = _label(_("Add the records you can't find. We'll keep searching for them every few "
                                     "minutes and let you know when they show up."), css_classes=("sd-t2",),
                                   wrap=True)
        box.append(self.wishes_empty)

        separator = Gtk.Separator()
        box.append(separator)

        ideas_header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        ideas_header.append(_label(_("Ideas for wishes"), css_classes=("sd-body-strong",)))
        ideas_header.append(_label(_("What you looked for and couldn't get. Make it a wish and we'll keep "
                                     "looking for you."), css_classes=("sd-t2",), wrap=True))
        box.append(ideas_header)
        self.ideas_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.ideas_list, "sd-wish-ideas")
        box.append(self.ideas_list)
        self.ideas_empty = _label(_("Nothing yet. When a search finds nothing, or a download doesn't finish, "
                                    "you'll see it here."), css_classes=("sd-t2",), wrap=True)
        box.append(self.ideas_empty)

        for label in (self.wishes_empty, self.ideas_empty, ideas_header.get_last_child()):
            label.set_max_width_chars(36)

        self.widget = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                         propagate_natural_width=True)
        self.widget.set_max_content_width(self.WIDTH)
        # 12 px from the box on its left (the card of the search ends there) and from the window, as every box
        self.widget.set_margin_start(12)
        self.widget.set_margin_end(12)
        self.widget.set_margin_bottom(12)
        self.widget.set_hexpand(False)
        add_css_class(self.widget, "sd-search-side-holder")
        self.widget.connect("map", self.refresh)

    def refresh(self, *_args):

        from pynicotine import sdwishideas  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.wishes import build_idea_row  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import FOUND  # pylint: disable=import-outside-toplevel

        wishes_page = self.searches.wishes_page
        wishes = wishes_page.get_wishes() if wishes_page is not None else []
        active = [row for row in wishes if row["state"] in {FOUND, "pending"}]
        active.sort(key=lambda row: (row["state"] != FOUND, -(row["created_at"] or 0)))

        while (child := self.wishes_list.get_row_at_index(0)) is not None:
            self.wishes_list.remove(child)

        for row in active[:8]:
            list_row = Gtk.ListBoxRow()
            list_row.sd_query = row["query"]
            line = Gtk.Box(spacing=12)
            add_css_class(line, "sd-wish-idea")
            icon = Gtk.Image(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER)
            add_css_class(icon, "accent" if row["state"] == FOUND else "sd-t2")
            line.append(icon)
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            texts.append(_label(row["query"]))
            status = _label(wishes_page.get_status_text(row), css_classes=("sd-t2", "sd-caption"))
            texts.append(status)
            line.append(texts)
            list_row.set_child(line)
            self.wishes_list.append(list_row)

        self.wishes_list.set_visible(bool(active))
        self.wishes_empty.set_visible(not active)

        while (child := self.ideas_list.get_row_at_index(0)) is not None:
            self.ideas_list.remove(child)

        ideas = sdwishideas.get_ideas(wishes_page.get_database() if wishes_page else None, wishes)

        for kind, query, detail, timestamp in ideas[:4]:
            self.ideas_list.append(build_idea_row(kind, query, detail, timestamp, self.on_idea_add,
                                                  self.on_idea_dismiss))

        self.ideas_list.set_visible(bool(ideas))
        self.ideas_empty.set_visible(not ideas)

    def on_add(self, *_args):

        text = self.add_entry.get_text().strip()

        if text:
            self.add_entry.set_text("")
            core_wishes().add(text)
            self.refresh()

    def on_idea_add(self, _button, query):
        core_wishes().add(query)
        self.refresh()

    def on_idea_dismiss(self, _button, query):
        from pynicotine import sdwishideas  # pylint: disable=import-outside-toplevel
        sdwishideas.dismiss(query)
        self.refresh()

    def on_wish_activated(self, _list_box, list_row):

        wishes_page = self.searches.wishes_page

        if wishes_page is not None:
            wishes_page.filter_chips["active"].set_active(True)
            wishes_page.selected_query = list_row.sd_query
            self.searches.show_wishes()
            wishes_page.update_list()


def core_wishes():
    from pynicotine.core import core  # pylint: disable=import-outside-toplevel
    return core.wishes
