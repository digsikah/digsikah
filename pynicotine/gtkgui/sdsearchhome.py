# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search before searching (D-361): instead of an empty frame with a sentence in the middle, your last
searches as chips (one click searches again), your wishes at a glance and a line of search tips."""

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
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
        # Recorregut 16-12 (4): since the field went to the first row (D-736), the column starts on the left,
        # under «Everyone» and the field, where the results start too; centred, it floated away from the field
        # Recorregut dd554e3 (4): and it ends where the field ends, so the field and «Recent searches» read as
        # one column (it went 190 px further). The left keeps the 16 px of every card inside the big box,
        # which Víctor wanted around the start page too (12-12)
        self.content = content
        self.clamp = Clamp(content, CONTENT_WIDTH, start=True, maximum_callback=self._get_column_width)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.append(self.clamp)

        # D-798 (Víctor, 17-12: «A · Pantalla buida»): before your first search, the empty screen of the rest of
        # the program (icon, title, a sentence, as Downloads), in the middle of the box, with the tip under it.
        # It was a big empty box with a small sentence and the tip in its top left corner
        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel
        self.empty_state = StateView(icon_name="sd-search-symbolic")
        empty_tip = _label(css_classes=("sd-t2",), wrap=True)
        empty_tip.set_justify(Gtk.Justification.CENTER)
        empty_tip.set_xalign(0.5)
        empty_tip.set_max_width_chars(60)
        empty_tip.set_margin_top(16)
        add_css_class(empty_tip, "sd-search-home-empty-tip")
        self.empty_tip = empty_tip
        self.empty_state.widget.append(empty_tip)
        page.append(self.empty_state.widget)
        scrolled.set_child(page)
        self._column_width = None

        # D-736: the field stays in the first row of the section (no hero search any more, D-548), so the start
        # page is what helps you search: your last searches and how to search
        # Last searches, as chips
        # Coherència 17-12 (18): «Recent searches» is the title of the box itself (its 48 px header with «Clear» and
        # the line, D-625, put by install_header), not a card inside a big empty box; the chips start 16 px from the
        # box's edge, as the content of every box with a header (Access, the details pane)
        self.recent_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(self.recent_card, "sd-search-home-recent")
        self.clear_button = _link(_("Clear"), self.on_clear_history)
        self.clear_button.set_tooltip_text(_("Forget your search history"))
        self.clear_button.set_valign(Gtk.Align.CENTER)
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
        wishes_title_row.append(_label(_("Wishes"), css_classes=("sd-box-title",)))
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
        self.tips = tips
        self.empty_tip.set_text(_("How to search: \"exact phrase\" for words together, -word to leave a word out, "
                                  "*ord for part of a word. More in Help (F1)"))

        scrolled.connect("map", self.refresh)

    def install_header(self, box):
        """The 48 px header of the box the start page is in (coherència 17-12, 18)."""

        header, _title = sdlayout.card_header(box, _("Recent searches"))
        header.append(self.clear_button)
        return header

    def _get_column_width(self):
        """As wide as from the left of the box to the end of the search field, plus the card's own margin."""

        field = getattr(self.searches, "sd_field_width", None)

        if field is None or not field.get_mapped() or not self.clamp.get_mapped():
            return None

        found_field, field_bounds = field.compute_bounds(self.clamp)
        found_card, card_bounds = self.recent_card.compute_bounds(self.clamp)

        if not found_field or not found_card:
            return None

        # The card's margin on the left is the same as on the right (.sd-browse-home)
        width = int(field_bounds.get_x() + field_bounds.get_width() + card_bounds.get_x())

        if width != self._column_width:
            # The bar can be laid out after the page: once more with the field where it really is
            if self._column_width is not None:
                GLib.idle_add(self._relayout_idle)

            self._column_width = width

        return width

    def _relayout_idle(self):
        self.clamp.queue_resize()
        return False

    @staticmethod
    def _card(title):

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(card, "sd-browse-home-card")
        add_css_class(card, "sd-search-home-card")

        title_row = Gtk.Box(spacing=8)
        title_row.append(_label(title, css_classes=("sd-box-title",), hexpand=True))  # D-751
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

        # D-674: a recent search that found little (an idea for a wish, D-632) has a small ☆ to wish for it
        ideas = self._get_search_ideas() if history else {}

        for term in history:
            chip = Gtk.Box(spacing=0)
            add_css_class(chip, "sd-search-home-chip")
            idea = ideas.get(" ".join(term.lower().split()))

            search_button = Gtk.Button(tooltip_text=_("Search again"))
            # D-516: a clock, as the recent searches of Windows' search; a soft ✕ that darkens on hover or focus
            search_content = Gtk.Box(spacing=6)
            search_content.append(Gtk.Image(icon_name="sd-history-symbolic"))
            search_content.append(_label(term))
            search_button.set_child(search_content)
            add_css_class(search_button, "flat")
            search_button.connect("clicked", self.on_search_again, term)
            chip.append(search_button)

            if idea is not None:
                num_results = idea
                add_css_class(chip, "sd-search-home-chip-idea")
                search_content.append(_label(
                    "· " + (_("no results") if not num_results else
                            ngettext("%(num)s result", "%(num)s results", num_results) % {
                                "num": humanize(num_results)}),
                    css_classes=("sd-t2",)))
                wish_button = Gtk.Button(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER,
                                         tooltip_text=_("Save as wish: we'll keep searching for it"))
                add_css_class(wish_button, "flat")
                add_css_class(wish_button, "sd-search-home-chip-wish")
                wish_button.connect("clicked", self.on_wish_term, term)
                chip.append(wish_button)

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
            self.empty_state.show_empty(_("The search history is turned off"),
                                        _("You can turn it on in Settings › Search."))
        else:
            self.empty_state.show_empty(
                _("You haven't searched for anything yet"),
                _("Type an artist, a record or a song above. Your searches will show up here, so you can repeat "
                  "them with one click."))

        # D-798: with no searches, the empty screen in the middle instead of the list and the tip at the top
        self.recent_empty.set_visible(False)
        self.recent_card.set_visible(bool(history))
        self.tips.set_visible(bool(history))
        self.empty_state.widget.set_visible(not history)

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

    def _get_search_ideas(self):
        """{term in lower case: number of results} of the searches that are ideas for wishes."""

        from pynicotine import sdwishideas  # pylint: disable=import-outside-toplevel

        wishes_page = self.searches.wishes_page

        if wishes_page is None:
            return {}

        ideas = sdwishideas.get_ideas(wishes_page.get_database(), wishes_page.get_wishes())
        return {" ".join(query.lower().split()): detail for kind, query, detail, _timestamp in ideas
                if kind == "search"}

    def on_wish_term(self, _button, term):
        # D-688: the window of the wish, to say what record it is
        from pynicotine.gtkgui.sdwishdialog import open_for_text  # pylint: disable=import-outside-toplevel
        open_for_text(self.searches.window, term, search_text=term)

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
        from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel
        WishDialog(self.searches.window).present()

    def on_found_activated(self, _list_box, list_row):

        wishes_page = self.searches.wishes_page

        if wishes_page is None:
            return

        wishes_page.filter_chips["active"].set_active(True)
        wishes_page.selected_query = list_row.sd_query
        wishes_page.update_list()
        self.searches.show_wishes()


class WishesFlyout:
    """D-674 (discreet version): your wishes, a click away and out of the way. A flat «★ Wishes N» button at the
    end of the row of searches (the star lights up when one has been found) opens a flyout, as the one of
    downloads in Edge: the wishes, found ones first; a click opens one as a tab of results (with the wish's own
    bar). A new wish comes from «Save as wish» in the results or from the ☆ of a recent search that found little.
    Under the wishes, the downloads you didn't finish, as ideas."""

    WIDTH = 400
    FILTER_FROM = 10  # with more wishes than this, a field to find one
    MAX_HEIGHT = 480

    def __init__(self, searches):

        self.searches = searches
        self.refresh_id = None

        button_content = Gtk.Box(spacing=8)
        self.button_star = Gtk.Image(icon_name="sd-star-symbolic")
        button_content.append(self.button_star)
        button_content.append(Gtk.Label(label=_("Wishes")))
        self.button_count = Gtk.Label(visible=False)
        add_css_class(self.button_count, "sd-t2")
        button_content.append(self.button_count)

        # Coherència 17-12 (8): a standard button, as the other commands of a first row («New message», «Clear
        # finished», «Add folder»); it was a text tab without a background
        self.toggle = Gtk.ToggleButton(child=button_content, valign=Gtk.Align.CENTER,
                                       tooltip_text=_("What we keep searching for you"))
        self.button = Gtk.Box(visible=True, valign=Gtk.Align.CENTER)
        add_css_class(self.button, "sd-wishes-bar")
        self.button.append(self.toggle)

        self.popover = Gtk.Popover(has_arrow=False, position=Gtk.PositionType.BOTTOM)
        add_css_class(self.popover, "sd-wishes-flyout")
        self.popover.set_parent(self.toggle)
        self.toggle.connect("toggled", self._on_toggled)
        self.popover.connect("closed", lambda *_args: self.toggle.set_active(False))

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, width_request=self.WIDTH)
        add_css_class(box, "sd-wishes-flyout-box")

        header = Gtk.Box(spacing=8)
        header.append(_label(_("Wishes"), css_classes=("sd-body-strong",)))
        header.append(_label(_("Records and songs you want"), css_classes=("sd-t2",), hexpand=True))

        # D-688: a wish by hand (artist and album or song)
        new_button = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=_("New wish"))
        new_content = Gtk.Box(spacing=6)
        new_content.append(Gtk.Image(icon_name="sd-add-symbolic"))
        new_content.append(Gtk.Label(label=_("New")))
        new_button.set_child(new_content)
        add_css_class(new_button, "flat")
        new_button.connect("clicked", self.on_new_wish)
        header.append(new_button)

        # «···» with Import and Export, as the old page of Wishes had
        from pynicotine.gtkgui.widgets.popupmenu import PopupMenu  # pylint: disable=import-outside-toplevel
        menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("More"))
        add_css_class(menu_button, "flat")
        wishes_page = searches.wishes_page
        menu = PopupMenu(searches.window.application)
        menu.add_items(
            ("#" + _("Import Wishes…"), lambda *_args: self._close_and(wishes_page.on_import)),
            ("#" + _("Export Wishes…"), lambda *_args: self._close_and(wishes_page.on_export))
        )
        menu.update_model()
        menu.set_menu_button(menu_button)
        header.append(menu_button)
        box.append(header)

        self.filter_entry = Gtk.SearchEntry(placeholder_text=_("Search your wishes"), hexpand=True, visible=False)
        self.filter_entry.connect("search-changed", self.refresh)
        box.append(self.filter_entry)

        self.wishes_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(self.wishes_list, "sd-wish-ideas")
        self.wishes_list.connect("row-activated", self.on_wish_activated)
        box.append(self.wishes_list)
        self.wishes_empty = _label(_("A wish is a record or a song you want. Right-click a result and choose “Wish "
                                     "for this album…”, or press “New”, and we'll keep searching for it."),
                                   css_classes=("sd-t2",), wrap=True)
        self.wishes_empty.set_max_width_chars(44)
        box.append(self.wishes_empty)

        self.ideas_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.ideas_box.append(Gtk.Separator())
        self.ideas_box.append(_label(_("Ideas · what you didn't find"), css_classes=("sd-body-strong",)))
        self.ideas_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.ideas_list, "sd-wish-ideas")
        self.ideas_box.append(self.ideas_list)
        box.append(self.ideas_box)

        # How often each one is searched: the server sets the pace, and it's better to say it (D-688)
        self.turns_label = _label(css_classes=("sd-t2", "sd-caption"), wrap=True)
        self.turns_label.set_max_width_chars(48)
        box.append(self.turns_label)

        scrolled = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True, max_content_height=self.MAX_HEIGHT)
        self.popover.set_child(scrolled)
        self.popover.connect("show", self.refresh)

        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        events.connect("souldigger-wishes-changed", self.on_wishes_changed)
        GLib.idle_add(self._update_button_idle)

    def popup(self):
        self.toggle.set_active(True)

    def _on_toggled(self, toggle):

        if toggle.get_active():
            self.popover.popup()
        else:
            self.popover.popdown()

    def _close_and(self, callback):
        self.popover.popdown()
        callback()

    def _get_wishes(self):

        from pynicotine.sdwishes import ACTIVE_STATES  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import FOUND  # pylint: disable=import-outside-toplevel

        wishes_page = self.searches.wishes_page
        wishes = wishes_page.get_wishes() if wishes_page is not None else []
        active = [row for row in wishes if row["state"] in ACTIVE_STATES]
        active.sort(key=lambda row: (row["state"] != FOUND, -(row["created_at"] or 0)))
        return wishes, active

    def _update_button_idle(self):
        self.update_button()
        return False

    def update_button(self, active=None):

        from pynicotine.sdwishes import FOUND  # pylint: disable=import-outside-toplevel

        if active is None:
            _wishes, active = self._get_wishes()

        self.button_count.set_text(humanize(len(active)))
        self.button_count.set_visible(bool(active))

        # The star lights up when a wish has been found: there's something waiting for you
        if any(row["state"] == FOUND for row in active):
            add_css_class(self.button_star, "accent")
        else:
            remove_css_class(self.button_star, "accent")

    def on_wishes_changed(self, *_args):

        if self.refresh_id is None:
            self.refresh_id = GLib.timeout_add(200, self._refresh_timeout)

    def _refresh_timeout(self):

        self.refresh_id = None

        if self.popover.get_visible():
            self.refresh()
        else:
            self.update_button()

        return False

    def refresh(self, *_args):

        from pynicotine import sdwishideas  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.wishes import build_idea_row  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdwishdialog import get_turns_text  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import FOUND  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import get_label  # pylint: disable=import-outside-toplevel

        wishes_page = self.searches.wishes_page
        wishes, active = self._get_wishes()
        self.update_button(active)

        self.filter_entry.set_visible(len(active) > self.FILTER_FROM or bool(self.filter_entry.get_text()))
        filter_text = self.filter_entry.get_text().strip().lower()
        shown = [row for row in active if filter_text in get_label(row).lower()
                 or filter_text in row["query"].lower()] if filter_text else active

        while (child := self.wishes_list.get_row_at_index(0)) is not None:
            self.wishes_list.remove(child)

        for row in shown:
            list_row = Gtk.ListBoxRow(tooltip_text=_("Open its results"))
            list_row.sd_query = row["query"]
            line = Gtk.Box(spacing=12)
            add_css_class(line, "sd-wish-idea")
            icon = Gtk.Image(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER)
            add_css_class(icon, "accent" if row["state"] == FOUND else "sd-t2")
            line.append(icon)
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            texts.append(_label(get_label(row)))
            status = _label(wishes_page.get_status_text(row), css_classes=("sd-caption",))
            add_css_class(status, "accent" if row["state"] == FOUND else "sd-t2")
            texts.append(status)
            line.append(texts)
            list_row.set_child(line)
            self.wishes_list.append(list_row)

        self.wishes_list.set_visible(bool(shown))
        self.wishes_empty.set_visible(not active)
        self.turns_label.set_label(get_turns_text(len(active)))
        self.turns_label.set_visible(bool(active))

        while (child := self.ideas_list.get_row_at_index(0)) is not None:
            self.ideas_list.remove(child)

        # The searches that found little are ideas in «Recent searches» already (a small ☆ on their chip); here
        # only the downloads you didn't finish
        ideas = [idea for idea in sdwishideas.get_ideas(wishes_page.get_database() if wishes_page else None, wishes)
                 if idea[0] == "download"]

        for kind, query, detail, timestamp in ideas[:4]:
            self.ideas_list.append(build_idea_row(kind, query, detail, timestamp, self.on_idea_add,
                                                  self.on_idea_dismiss))

        self.ideas_box.set_visible(bool(ideas))

    def on_idea_add(self, _button, query):
        from pynicotine.gtkgui.sdwishdialog import open_for_text  # pylint: disable=import-outside-toplevel
        self.popover.popdown()
        open_for_text(self.searches.window, query)

    def on_new_wish(self, *_args):
        from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel
        self.popover.popdown()
        WishDialog(self.searches.window).present()

    def on_idea_dismiss(self, _button, query):
        from pynicotine import sdwishideas  # pylint: disable=import-outside-toplevel
        sdwishideas.dismiss(query)
        self.refresh()

    def on_wish_activated(self, _list_box, list_row):
        self.popover.popdown()
        self.searches.open_wish(list_row.sd_query)
