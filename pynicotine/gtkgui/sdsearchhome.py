# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search before searching: instead of an empty frame with a sentence in the middle, your last searches as chips (one
click searches again), your wishes at a glance and a line of search tips."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine import sdwishideas
from pynicotine.config import config
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.sdfind import fold
from pynicotine.utils import human_duration_approx
from pynicotine.utils import humanize
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label

MAX_RECENT = 16
CONTENT_WIDTH = 720  # A search is short; 1000 px made the field too long to read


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

        # A column in the middle, as wide as Settings' cards, one card under the other: edge to edge looked crude on a
        # big screen
        from pynicotine.gtkgui.widgets.sdclamp import Clamp  # pylint: disable=import-outside-toplevel

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        add_css_class(content, "sd-browse-home")
        add_css_class(content, "sd-search-home")
        # The field is in the first row, so the column starts on the left, under Everyone and the field, where the
        # results start too; centred, it floated away from the field. It ends where the field ends, so the field and
        # Recent searches read as one column. The left keeps the 16 px of every card inside the big box
        self.content = content
        self.clamp = Clamp(content, CONTENT_WIDTH, start=True, maximum_callback=self._get_column_width)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.append(self.clamp)

        # Before your first search, the same empty screen as the rest of the program (icon, title, a sentence, as in
        # Downloads), in the middle of the box, with the tip under it
        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel
        self.empty_state = StateView(icon_name="sd-search-symbolic")
        empty_tip = new_label(css_classes=("sd-t2",), wrap=True)
        empty_tip.set_justify(Gtk.Justification.CENTER)
        empty_tip.set_xalign(0.5)
        empty_tip.set_max_width_chars(60)
        empty_tip.set_margin_top(16)
        add_css_class(empty_tip, "sd-search-home-empty-tip")
        self.empty_tip = empty_tip
        self.empty_state.widget.append(readable_text(empty_tip, centred=True))
        page.append(self.empty_state.widget)
        scrolled.set_child(page)
        self._column_width = None

        # The field stays in the first row of the section, so the start page is what helps you search: your last
        # searches and how to search.
        # Last searches, as chips. Recent searches is the title of the box itself (its 48 px header with the line,
        # set by install_header), not a card inside a big empty box; the chips start 16 px from the box's edge, as
        # the content of every box with a header (Access, the details pane)
        self.recent_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(self.recent_card, "sd-search-home-recent")
        # After the last chip, not in the header: at the far right of a wide window it was too far from what it deletes
        self.clear_button = _link(_("Delete them all"), self.on_clear_history)
        self.clear_button.set_tooltip_text(_("Forget your search history"))
        # One after the other, each as wide as its text (a FlowBox spread them out with gaps)
        from pynicotine.gtkgui.sddiscover import create_wrap_box
        self.chips = create_wrap_box()
        add_css_class(self.chips, "sd-search-home-chips")
        self.recent_card.append(self.chips)
        self.recent_empty = new_label(css_classes=("sd-t2",), wrap=True)
        add_css_class(self.recent_empty, "sd-search-home-empty")
        self.recent_card.append(readable_text(self.recent_empty))
        content.append(self.recent_card)

        # How to search, in one line, like the ⓘ of the field: small and grey, a hint and not a block
        tips = Gtk.Box(spacing=6)
        add_css_class(tips, "sd-search-home-tip")
        tips.append(sdlayout.first_line_icon("sd-info-symbolic"))
        tips.append(readable_text(new_label(
            _("How to search: \"exact phrase\" for words together, -word to leave a word out, *ord for part of a "
              "word. More in Help (F1)"), css_classes=("sd-t2",), wrap=True, hexpand=True)))
        content.append(tips)
        self.tips = tips
        self.empty_tip.set_text(_("How to search: \"exact phrase\" for words together, -word to leave a word out, "
                                  "*ord for part of a word. More in Help (F1)"))

        scrolled.connect("map", self.refresh)

    def install_header(self, box):
        """The 48 px header of the box the start page is in."""

        header, _title = sdlayout.card_header(box, _("Recent searches"))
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
        title_row.append(new_label(title, css_classes=("sd-box-title",), hexpand=True))
        card.append(title_row)
        return card, title_row

    # Refresh #

    def refresh(self, *_args):
        self._refresh_recent()

    def _refresh_recent(self):

        clear_box(self.chips)
        history_enabled = config.sections["searches"]["enable_history"]
        history = [str(term) for term in config.sections["searches"]["history"]][:MAX_RECENT] \
            if history_enabled else []

        # A recent search that found nothing, or only locked files, has a small ☆ to wish for it
        ideas = self._get_search_ideas() if history else {}

        for term in history:
            chip = Gtk.Box(spacing=0)
            add_css_class(chip, "sd-search-home-chip")
            idea = ideas.get(" ".join(term.lower().split()))

            search_button = Gtk.Button(tooltip_text=_("Search again"))
            # A clock, like the recent searches of Windows search; a soft ✕ that darkens on hover or focus
            search_content = Gtk.Box(spacing=6)
            search_content.append(Gtk.Image(icon_name="sd-history-symbolic"))
            search_content.append(new_label(term))
            search_button.set_child(search_content)
            add_css_class(search_button, "flat")
            search_button.connect("clicked", self.on_search_again, term)
            chip.append(search_button)

            if idea is not None:
                add_css_class(chip, "sd-search-home-chip-idea")
                search_content.append(new_label(
                    "· " + (_("only locked") if idea == sdwishideas.LOCKED else _("no results")),
                    css_classes=("sd-t2",)))
                wish_button = Gtk.Button(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER,
                                         tooltip_text=_("Save as wish: we'll keep searching for it"))
                add_css_class(wish_button, "flat")
                add_css_class(wish_button, "sd-search-home-chip-wish")
                wish_button.connect("clicked", self.on_wish_term, term, idea)
                chip.append(wish_button)

            remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove from history"),
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-search-home-chip-remove")
            remove_button.connect("clicked", self.on_remove_term, term)
            chip.append(remove_button)

            self.chips.append(chip)

        if history:
            self.chips.append(self.clear_button)

        self.chips.set_visible(bool(history))

        if not history_enabled:
            self.empty_state.show_empty(_("The search history is turned off"),
                                        _("You can turn it on in Settings › Search."))
        else:
            self.empty_state.show_empty(
                _("You haven't searched for anything yet"),
                _("Type an artist, a record or a song above. Your searches will show up here, so you can repeat "
                  "them with one click."))

        # With no searches, the empty screen in the middle instead of the list and the tip at the top
        self.recent_empty.set_visible(False)
        self.recent_card.set_visible(bool(history))
        self.tips.set_visible(bool(history))
        self.empty_state.widget.set_visible(not history)

    # Actions #

    def on_search_again(self, _button, term):
        self.searches.search_combobox.set_text(term)
        self.searches.on_search()

    def _get_search_ideas(self):
        """{term in lower case: why it's an idea for a wish}."""

        wishes_data = self.searches.wishes_data

        if wishes_data is None:
            return {}

        return sdwishideas.get_ideas(wishes_data.get_wishes())

    def on_wish_term(self, _button, term, reason):
        # The wish dialog, to say what record it is
        from pynicotine.gtkgui.sdwishdialog import open_for_text  # pylint: disable=import-outside-toplevel
        open_for_text(self.searches.window, term, search_text=term, unlocked_only=reason == sdwishideas.LOCKED)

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


class WishesFlyout:
    """Your wishes, a click away and out of the way. A flat ★ Wishes N button at the end of the row of searches (the
    star lights up when one has been found) opens a flyout, like Edge's downloads: the wishes, found ones first; a
    click opens one as a tab of results (with the wish's own bar). A new wish comes from Save as wish in the
    results or from the ☆ of a recent search, for one that found nothing you can download."""

    WIDTH = 360  # Like the bell's flyout
    FILTER_FROM = 10  # with more wishes than this, a field to find one
    MAX_HEIGHT = 360  # of the list: with what stays around it, as tall as the bell's

    def __init__(self, searches):

        self.searches = searches
        self.refresh_id = None
        self.menu_query = None
        self.clicked_query = None

        button_content = Gtk.Box(spacing=8)
        self.button_star = Gtk.Image(icon_name="sd-star-symbolic")
        button_content.append(self.button_star)
        button_content.append(Gtk.Label(label=_("Wishes")))
        self.button_count = Gtk.Label(visible=False)
        add_css_class(self.button_count, "sd-t2")
        button_content.append(self.button_count)

        # A standard button, like the other commands of a first row (Clear finished)
        self.toggle = Gtk.ToggleButton(child=button_content, valign=Gtk.Align.CENTER,
                                       tooltip_text=_("What we keep searching for you"))
        self.button = Gtk.Box(visible=True, valign=Gtk.Align.CENTER)
        add_css_class(self.button, "sd-wishes-bar")
        self.button.append(self.toggle)

        # The same flyout as the bell's: its right edge on the button's, 8 px under it, 360 px wide and
        # the rows as the items of Activity
        self.popover = Gtk.Popover(has_arrow=False, position=Gtk.PositionType.BOTTOM, halign=Gtk.Align.END)
        set_flyout_gap(self.popover)
        add_css_class(self.popover, "sd-wishes-flyout")
        self.popover.set_parent(self.toggle)
        self.toggle.connect("toggled", self._on_toggled)
        self.popover.connect("closed", lambda *_args: self.toggle.set_active(False))

        # What stays (commands, field, save this search) over what scrolls, with a line between, like the bell
        outer = self.outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=self.WIDTH)
        add_css_class(outer, "sd-wishes-flyout-box")

        # Without a title: the button that opens it already says "Wishes"
        set_name(self.popover, _("Wishes"))
        self.header = Gtk.Box(spacing=8, margin_start=4, margin_end=4, margin_top=8, margin_bottom=8)
        add_css_class(self.header, "sd-wishes-commands")

        # A wish by hand (artist and album or song)
        new_button = with_icon(Gtk.Button(label=_("New wish"), halign=Gtk.Align.START, valign=Gtk.Align.CENTER,
                                          hexpand=True), "sd-add-symbolic")
        add_css_class(new_button, "flat")
        add_css_class(new_button, "sd-link")  # as "Mark all as read" of the bell
        new_button.connect("clicked", self.on_new_wish)
        self.header.append(new_button)

        # With many wishes, in the line of the commands: as long as a name, not from side to side in a line of its own
        self.filter_entry = Gtk.SearchEntry(placeholder_text=_("Search"), valign=Gtk.Align.CENTER, visible=False,
                                            width_request=140, max_width_chars=1)
        set_name(self.filter_entry, _("Search your wishes"))
        self.filter_entry.connect("search-changed", self.refresh)
        self.header.append(self.filter_entry)

        # "···" with Import and Export, as the old page of Wishes had
        from pynicotine.gtkgui.widgets.popupmenu import PopupMenu  # pylint: disable=import-outside-toplevel
        # Flat as "New wish" beside it (it kept a frame: the class doesn't reach the button inside a MenuButton)
        menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("More"),
                                     has_frame=False)
        add_css_class(menu_button, "sd-icon-button")  # as wide as the ones of the rows, right under it
        wishes_data = searches.wishes_data
        menu = PopupMenu(searches.window.application)
        menu.add_items(
            ("#" + _("Import Wishes…"), lambda *_args: self._close_and(wishes_data.on_import)),
            ("#" + _("Export Wishes…"), lambda *_args: self._close_and(wishes_data.on_export))
        )
        menu.update_model()
        menu.set_menu_button(menu_button)
        self.header.append(menu_button)
        outer.append(self.header)

        # Save this search lives here, not as a second ☆ button in the bar of the results (two buttons with the same
        # star a few pixels apart, doing different things). Only with a search open that found nothing you can
        # download
        self.save_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True,
                                     margin_start=4, margin_end=4, margin_bottom=4, visible=False)
        add_css_class(self.save_list, "sd-wish-ideas")
        self.save_list.connect("row-activated", self.on_save_search)
        save_row = Gtk.ListBoxRow(tooltip_text=_("What will count as found is shown before saving it"))
        save_line = Gtk.Box(spacing=12)
        add_css_class(save_line, "sd-wish-idea")
        # The star, as wherever a search is saved as a wish
        save_line.append(Gtk.Image(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER))
        save_texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        save_texts.append(new_label(_("Save this search as a wish")))
        self.save_term = new_label(css_classes=("sd-caption", "sd-t2"))
        self.save_term.set_max_width_chars(30)
        save_texts.append(self.save_term)
        save_line.append(save_texts)
        save_row.set_child(save_line)
        self.save_list.append(save_row)
        outer.append(self.save_list)
        self.top_line = Gtk.Separator()
        outer.append(self.top_line)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        self.wishes_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True,
                                       margin_start=4, margin_end=4, margin_top=4, margin_bottom=4)
        add_css_class(self.wishes_list, "sd-wish-ideas")
        self.wishes_list.connect("row-activated", self.on_wish_activated)
        self.wishes_list.set_header_func(self._set_group_title)
        box.append(self.wishes_list)

        # The ··· of each wish and the right click on its row: the commands of an open wish, without opening it
        self.wish_menu = PopupMenu(searches.window.application, self.wishes_list, self.on_wish_menu)
        self.wish_menu.add_items(
            ("#" + _("Search now"), self.on_search_wish_now),
            ("#" + _("Edit Wish"), self.on_edit_wish),
            ("", None),
            ("#" + _("Remove wish"), self.on_remove_wish)
        )
        self.wishes_list.sd_select_row_at = self._pick_wish_at
        self.no_match = new_label(_("No results"), css_classes=("sd-t2",))
        self.no_match.set_margin_start(16)
        self.no_match.set_margin_end(16)
        self.no_match.set_margin_top(12)
        self.no_match.set_margin_bottom(12)
        box.append(self.no_match)
        self.wishes_empty = self._create_empty(wishes_data)
        box.append(self.wishes_empty)

        # How often each one is searched: the server sets the pace, and it's better to say it
        self.turns_label = new_label(css_classes=("sd-t2", "sd-caption"), wrap=True)
        # A text whose natural width is over the flyout's makes GTK place it as if it were that wide, away from the
        # right edge of its button (with two wishes or more, 54 px): no text asks for more than it gets
        self.turns_label.set_max_width_chars(30)
        add_css_class(self.turns_label, "sd-wishes-footer")

        # The footer stays under the list, not at its end: with a long list it was cut in half at the bottom edge
        scrolled = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True,
                                      max_content_height=round(self.MAX_HEIGHT * get_ui_scale()))
        outer.append(scrolled)
        self.bottom_line = Gtk.Separator()
        outer.append(self.bottom_line)
        outer.append(self.turns_label)
        self.popover.set_child(outer)
        self.popover.connect("show", self.refresh)

        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        events.connect("souldigger-wishes-changed", self.on_wishes_changed)
        GLib.idle_add(self._update_button_idle)

    def _create_empty(self, wishes_data):
        """No wishes: what goes here, with the commands that make sense now (there is nothing to export). Laid out as a
        teaching tip of Windows (a small icon beside the title, everything from the left) and only as wide as its
        buttons: centred in the 360 px of the list, most of it was air. Its button isn't the accent one: the usual way
        to a wish is a search that finds nothing, whose own button is."""

        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=16, margin_end=16,
                        margin_top=16, margin_bottom=4, visible=False)
        # The icon and the texts, under the ones of "Save this search as a wish" when it shows
        texts = Gtk.Grid(column_spacing=12, row_spacing=4)
        icon = Gtk.Image(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-t2")
        texts.attach(icon, 0, 0, 1, 1)
        texts.attach(new_label(_("No wishes yet"), css_classes=("sd-body-strong",), hexpand=True), 1, 0, 1, 1)
        text = new_label(_("Save what you can't find and we'll tell you when it can be downloaded."),
                         css_classes=("sd-t2",), wrap=True)
        text.set_max_width_chars(30)
        texts.attach(text, 1, 1, 1, 1)
        empty.append(texts)

        buttons = Gtk.Box(spacing=8)
        new_button = with_icon(Gtk.Button(label=_("New wish")), "sd-add-symbolic")
        new_button.connect("clicked", self.on_new_wish)
        buttons.append(new_button)
        import_button = Gtk.Button(label=_("Import a list…"))
        import_button.connect("clicked", lambda *_args: self._close_and(wishes_data.on_import))
        buttons.append(import_button)
        empty.append(buttons)
        return empty

    @staticmethod
    def _set_group_title(list_row, previous_row):
        """Found first, then the ones still searched for: a title for each group, like the days of the bell."""

        if previous_row is not None and previous_row.sd_is_found == list_row.sd_is_found:
            list_row.set_header(None)
            return

        title = new_label(_("Found ones") if list_row.sd_is_found else _("Still searching"),
                          css_classes=("sd-body-strong", "sd-wishes-group"))
        list_row.set_header(title)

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

        wishes_data = self.searches.wishes_data
        wishes = wishes_data.get_wishes() if wishes_data is not None else []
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

        from pynicotine.gtkgui.sdwishdialog import get_turn_interval  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import FOUND  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import KIND_TEXT  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import get_kind  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import get_label  # pylint: disable=import-outside-toplevel

        wishes_data = self.searches.wishes_data
        _wishes, active = self._get_wishes()
        self.update_button(active)

        page = self._get_open_search()
        self.save_list.set_visible(page is not None)

        if page is not None:
            self.save_term.set_label(page.text)

        self.filter_entry.set_visible(len(active) > self.FILTER_FROM or bool(self.filter_entry.get_text()))
        filter_text = fold(self.filter_entry.get_text().strip())[0]
        shown = [row for row in active if filter_text in fold(get_label(row))[0]
                 or filter_text in fold(row["query"])[0]] if filter_text else active

        while (child := self.wishes_list.get_row_at_index(0)) is not None:
            self.wishes_list.remove(child)

        for row in shown:
            is_found = row["state"] == FOUND
            has_record = get_kind(row) != KIND_TEXT
            list_row = Gtk.ListBoxRow(tooltip_text=_("Open its results"))
            list_row.sd_query = row["query"]
            list_row.sd_is_found = is_found
            line = Gtk.Box(spacing=8)
            add_css_class(line, "sd-wish-idea")

            # The record first, as you'd look for it; under it the artist and only what is out of the ordinary: the
            # title of the group already says whether it's found
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            name = new_label(row["title"] if has_record else row["query"])
            name.set_max_width_chars(30)
            texts.append(name)
            detail = " · ".join(part for part in (row["artist"] if has_record else "",
                                                  wishes_data.get_list_detail(row)) if part)

            if detail:
                detail_label = new_label(detail, css_classes=("sd-caption", "accent" if is_found else "sd-t2"))
                detail_label.set_max_width_chars(30)
                texts.append(detail_label)

            line.append(texts)
            more_button = Gtk.Button(icon_name="sd-more-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("More"))
            add_css_class(more_button, "flat")
            add_css_class(more_button, "sd-icon-button")
            more_button.connect("clicked", self.on_wish_more, row["query"])
            line.append(more_button)
            list_row.set_child(line)
            self.wishes_list.append(list_row)

        self.wishes_list.set_visible(bool(shown))
        self.no_match.set_visible(bool(active) and not shown)
        self.wishes_empty.set_visible(not active)
        # Without wishes, only as wide as its text and buttons
        self.outer.set_size_request(self.WIDTH if active else -1, -1)
        self.header.set_visible(bool(active))
        self.save_list.set_margin_top(0 if active else 4)
        self.top_line.set_visible(bool(active) or page is not None)
        self.bottom_line.set_visible(bool(active))
        self.turns_label.set_label(_("Each one is searched about every %s.")
                                   % human_duration_approx(get_turn_interval(len(active))))
        self.turns_label.set_visible(bool(active))

    def _get_open_search(self):
        """The search tab you're on, if it can become a wish: it found nothing, or only locked files (and it isn't
        already one, nor of a room or a user)."""

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel

        container = self.searches.get_current_page()
        page = next((tab for tab in self.searches.pages.values() if tab.container is container), None)

        if page is None or page.mode not in {SearchMode.GLOBAL, SearchMode.BUDDIES} or not page.text:
            return None

        if core.search.is_wish(page.text) or page.sd_get_wish_reason() is None:
            return None

        return page

    def on_save_search(self, *_args):

        page = self._get_open_search()
        self.popover.popdown()

        if page is not None:
            page.on_add_wish()

    def on_new_wish(self, *_args):
        from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel
        self.popover.popdown()
        WishDialog(self.searches.window).present()

    def _pick_wish_at(self, _pos_x, pos_y):

        list_row = self.wishes_list.get_row_at_y(int(pos_y))
        self.clicked_query = list_row.sd_query if list_row is not None else None
        return list_row is not None

    def on_wish_more(self, button, query):
        self.clicked_query = query
        self.wish_menu.popup_from_button(button)

    def on_wish_menu(self, *_args):

        if self.clicked_query is None:
            # With the keyboard (the menu key): the wish that has the focus
            list_row = self.wishes_list.get_focus_child()
            self.clicked_query = getattr(list_row, "sd_query", None)

        self.menu_query, self.clicked_query = self.clicked_query, None

    def on_search_wish_now(self, *_args):

        # The flyout stays open
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        if self.menu_query:
            core.wishes.search_now(self.menu_query)
            show_note(_("Searching…"))

    def on_edit_wish(self, *_args):

        from pynicotine.gtkgui.sdwishdialog import open_to_edit  # pylint: disable=import-outside-toplevel

        row = next((wish for wish in self._get_wishes()[1] if wish["query"] == self.menu_query), None)

        if row is not None:
            self.popover.popdown()
            open_to_edit(self.searches.window, row)

    def on_remove_wish(self, *_args):

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        # It stays open too, to remove several in a row
        if self.menu_query:
            core.wishes.remove(self.menu_query)

    def on_wish_activated(self, _list_box, list_row):
        self.popover.popdown()
        self.searches.open_wish(list_row.sd_query)
