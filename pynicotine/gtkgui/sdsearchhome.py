# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search before searching: the empty screen with how to search, and the flyout of your wishes."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.sdfind import fold
from pynicotine.utils import humanize
from pynicotine.gtkgui.sdcommon import new_label


class SearchHome:
    """The page of a new search: the empty screen of the rest of the program (icon, title and a sentence, as in
    Downloads), with how to search. Your recent searches are under the field (sdrecentflyout.py)."""

    def __init__(self, searches):

        self.searches = searches

        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel
        self.state_view = StateView(icon_name="sd-search-symbolic")
        tip = new_label(_("How to search: \"exact phrase\" for words together, -word to leave a word out, "
                          "*ord for part of a word. More in Help (F1)"), css_classes=("sd-t2",), wrap=True)
        tip.set_justify(Gtk.Justification.CENTER)
        tip.set_xalign(0.5)
        tip.set_max_width_chars(60)
        tip.set_margin_top(16)
        self.state_view.widget.append(readable_text(tip, centred=True))

        self.widget = Gtk.ScrolledWindow(child=self.state_view.widget, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         hexpand=True, vexpand=True, visible=True)
        self.widget.connect("map", self.refresh)
        self.refresh()

    def refresh(self, *_args):

        searches_config = config.sections["searches"]
        is_first = (searches_config["enable_history"] and not searches_config["history"]
                    and not self.searches.pages)

        self.state_view.show_empty(
            _("You haven't searched for anything yet") if is_first else _("New Search"),
            _("Type an artist, an album or a song above. Click the field to see your recent searches.")
            if self.searches.sd_recent_flyout.get_terms() else _("Type an artist, an album or a song above."))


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
        self.has_groups = False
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
        self.wishes_list.sd_select_row_at = self._pick_wish_at
        self.no_match = new_label(_("No results"), css_classes=("sd-t2",))
        self.no_match.set_margin_start(16)
        self.no_match.set_margin_end(16)
        self.no_match.set_margin_top(12)
        self.no_match.set_margin_bottom(12)
        box.append(self.no_match)
        self.wishes_empty = self._create_empty(wishes_data)
        box.append(self.wishes_empty)

        scrolled = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True,
                                      max_content_height=round(self.MAX_HEIGHT * get_ui_scale()))
        outer.append(scrolled)
        self.popover.set_child(outer)
        self.popover.connect("show", self.refresh)

        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        events.connect("souldigger-wishes-changed", self.on_wishes_changed)
        GLib.idle_add(self._update_button_idle)

    def _create_empty(self, wishes_data):
        """No wishes: what goes here, with the commands that make sense now (there is nothing to export). Everything
        from the left and only as wide as its buttons: centred in the 360 px of the list, most of it was air. Without
        an icon, unlike the empty screens: the button that opens it, right above, already has the star. Its button
        isn't the accent one: the usual way to a wish is a search that finds nothing, whose own button is."""

        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=16, margin_end=16,
                        margin_top=16, margin_bottom=12, visible=False)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        texts.append(new_label(_("No wishes yet"), css_classes=("sd-body-strong",)))
        text = new_label(_("Save what you can't find and we'll tell you when it can be downloaded."),
                         css_classes=("sd-t2",), wrap=True)
        text.set_max_width_chars(30)
        texts.append(text)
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

    def _set_group_title(self, list_row, previous_row):
        """Found first, then the ones still searched for, and last the ones downloaded these days: a title for each
        group, like the days of the bell. Small and grey, so the wishes stand out, and only with more than one group:
        a single one says nothing."""

        if not self.has_groups or (previous_row is not None and previous_row.sd_group == list_row.sd_group):
            list_row.set_header(None)
            return

        title = new_label(list_row.sd_group, css_classes=("sd-caption", "sd-t2", "sd-wishes-group"))

        if previous_row is not None:
            add_css_class(title, "sd-wishes-next-group")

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

    def _get_downloaded(self, wishes):
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        return core.wishes.get_recent_downloaded(wishes) if core.wishes is not None else []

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

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import DOWNLOADED  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import FOUND  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import KIND_TEXT  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import get_kind  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import get_label  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import is_unlocked_only  # pylint: disable=import-outside-toplevel

        wishes_data = self.searches.wishes_data
        wishes, active = self._get_wishes()
        self.update_button(active)
        listed = active + self._get_downloaded(wishes)

        page = self._get_open_search()
        self.save_list.set_visible(page is not None)

        if page is not None:
            self.save_term.set_label(page.text)

        self.filter_entry.set_visible(len(listed) > self.FILTER_FROM or bool(self.filter_entry.get_text()))
        filter_text = fold(self.filter_entry.get_text().strip())[0]
        shown = [row for row in listed if filter_text in fold(get_label(row))[0]
                 or filter_text in fold(row["query"])[0]] if filter_text else listed

        while (child := self.wishes_list.get_row_at_index(0)) is not None:
            self.wishes_list.remove(child)

        groups = {FOUND: _("Found ones"), DOWNLOADED: _("Downloaded ones")}
        self.has_groups = len({groups.get(row["state"]) for row in shown}) > 1

        for row in shown:
            is_found = row["state"] == FOUND
            has_record = get_kind(row) != KIND_TEXT
            is_downloaded = row["state"] == DOWNLOADED
            list_row = Gtk.ListBoxRow(
                tooltip_text=_("Show in Downloads") if is_downloaded else _("Open its results"))
            list_row.sd_query = row["query"]
            list_row.sd_group = groups.get(row["state"]) or _("Still searching")
            list_row.sd_is_downloaded = is_downloaded
            line = Gtk.Box(spacing=8)
            add_css_class(line, "sd-wish-idea")

            # The record stands out, as you'd look for it; under it the artist, and in a line of its own only what is
            # out of the ordinary, which is the news of the wish
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            name = new_label(row["title"] if has_record else row["query"], css_classes=("sd-list-strong",))
            # A text whose natural width is over the flyout's makes GTK place it as if it were that wide, away from the
            # right edge of its button (54 px): none asks for more than it gets
            name.set_max_width_chars(30)
            texts.append(name)

            if has_record and row["artist"]:
                artist = new_label(row["artist"], css_classes=("sd-caption", "sd-t2"))
                artist.set_max_width_chars(30)
                texts.append(artist)

            detail = wishes_data.get_list_detail(row)

            if detail:
                detail_line = Gtk.Box(spacing=4)

                if not is_found and not is_downloaded and is_unlocked_only(row) and core.wishes.get_status(row)[1]:
                    lock = Gtk.Image(icon_name="sd-lock-symbolic", pixel_size=12)
                    add_css_class(lock, "sd-t2")
                    detail_line.append(lock)

                detail_label = new_label(detail, css_classes=("sd-caption", "accent" if is_found else "sd-t2"),
                                         hexpand=True)
                detail_label.set_max_width_chars(30)
                detail_line.append(detail_label)
                texts.append(detail_line)

            line.append(texts)
            more_button = Gtk.Button(icon_name="sd-more-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("More"))
            add_css_class(more_button, "flat")
            add_css_class(more_button, "sd-icon-button")
            more_button.connect("clicked", self.on_wish_more, row["query"])
            line.append(more_button)
            list_row.set_child(line)
            self.wishes_list.append(list_row)

        self.wishes_list.set_visible(bool(shown))
        self.no_match.set_visible(bool(listed) and not shown)
        self.wishes_empty.set_visible(not listed)
        # Without wishes, only as wide as its text and buttons
        self.outer.set_size_request(self.WIDTH if listed else -1, -1)
        self.header.set_visible(bool(listed))
        self.save_list.set_margin_top(0 if listed else 4)
        self.top_line.set_visible(bool(listed) or page is not None)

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

    def on_wish_menu(self, menu, *_args):

        if self.clicked_query is None:
            # With the keyboard (the menu key): the wish that has the focus
            list_row = self.wishes_list.get_focus_child()
            self.clicked_query = getattr(list_row, "sd_query", None)

        self.menu_query, self.clicked_query = self.clicked_query, None
        is_downloaded = any(row["query"] == self.menu_query for row in self._get_downloaded(self._get_wishes()[0]))
        menu.clear()

        if is_downloaded:
            # Nothing to search nor to edit: only whether it was the one
            menu.add_items(
                ("#" + _("Not this one, keep searching"), self.on_keep_searching),
                ("", None),
                ("#" + _("Remove from list"), self.on_remove_wish)
            )
        else:
            menu.add_items(
                ("#" + _("Search now"), self.on_search_wish_now),
                ("#" + _("Edit Wish"), self.on_edit_wish),
                ("", None),
                ("#" + _("Remove wish"), self.on_remove_wish)
            )

        menu.update_model()

    def on_search_wish_now(self, *_args):

        # The flyout stays open
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        if self.menu_query:
            core.wishes.search_now(self.menu_query)
            show_note(_("Searching…"))

    def on_keep_searching(self, *_args):

        # It goes up to the ones still searched for, in sight
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        if self.menu_query:
            core.wishes.keep_searching(self.menu_query)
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

        if list_row.sd_is_downloaded:
            window = self.searches.window
            window.sd_chrome.bell.show_download_folder(
                self.searches.wishes_data.get_download_folder(list_row.sd_query))
            return

        self.searches.open_wish(list_row.sd_query)
