# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Activity: the page behind the bell. What happened to you in the last 30 days, day by day, with what you can do about
each thing. History is another thing: every file that went up or down."""

import os

from functools import partial
from html import escape
from html import unescape

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdbell import get_refused_songs
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import selector_bar
from pynicotine.gtkgui.sdopen import show_in_shares
from pynicotine.gtkgui.sdopen import show_own_album
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import LooseSong
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_clock
from pynicotine.sddates import format_day_heading
from pynicotine.sddates import format_time_ago
from pynicotine.sddates import get_days_ago
from pynicotine.sdquality import unpack_quality
from pynicotine.sdsongs import get_album_quality
from pynicotine.utils import humanize

CONTENT_WIDTH = 1000
DENIED_WIDTH = 360           # as the side panels
SIDE_BY_SIDE_WIDTH = 860     # with less, one column
COVER_SIZE = 40
MAX_DENIED = 5               # the last ones: they matter least, and History has them all
NUM_FIRST_ROWS = 20          # more than fit in the window. The rest come a few at a time, without holding it up
NUM_NEXT_ROWS = 4

FILTERS = {
    "all": None,
    "downloads": {"done", "wish_done", "check", "disk"},
    "wishes": {"wish", "wish_done", "music"},
    "users": {"request", "locked_download", "access_granted", "pm"}
}


def sync_list(list_box, rows):
    """keep_or_create() of the bell, for a Gtk.ListBox."""

    old_rows = {}
    index = 0

    while (row := list_box.get_row_at_index(index)) is not None:
        old_rows[row.sd_key] = row
        index += 1

    for key in old_rows.keys() - {row[0] for row in rows}:
        old_row = old_rows.pop(key)
        list_box.remove(old_row)
        release_page(old_row)

    for index, (key, create, update, data) in enumerate(rows):
        row = old_rows.get(key)
        is_new = row is None

        if is_new:
            row = create(data)
            row.sd_key = key
            list_box.insert(row, index)

        elif row.get_index() != index:
            list_box.remove(row)
            list_box.insert(row, index)

        update(row, data)

        if is_new:
            yield row


class ActivityPage:

    def __init__(self, bell):

        self.bell = bell
        self.window = bell.window
        self.filter_id = "all"
        self.fill_id = None
        self.albums = {}        # folder: (username, what its quality is read from, one of its songs)
        self.covers = CoverLoader(size=COVER_SIZE * 2)
        self.is_filled = False

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, margin_start=EDGE, margin_end=EDGE,
                              hexpand=True, vexpand=True)
        self.widget.append(Clamp(self._create_toolbar(), CONTENT_WIDTH))

        self.days_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True)
        self.denied_card = self._create_denied_card()
        self.columns = Gtk.Box(spacing=GAP, hexpand=True, valign=Gtk.Align.START, margin_bottom=GAP)
        self.main_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True)
        self.empty_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.empty_card, "sd-card")
        add_css_class(self.empty_card, "sd-activity-empty")
        self.main_column.append(self.empty_card)
        self.main_column.append(self.days_box)
        self.columns.append(self.main_column)
        self.columns.append(self.denied_card)
        self.filter_buttons["all"].set_active(True)

        self.scrolled = Gtk.ScrolledWindow(
            child=Clamp(AdaptiveWidth(self.columns, 480, self.on_width), CONTENT_WIDTH),
            hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.widget.append(self.scrolled)
        self.widget.connect("map", self.on_map)

        for event_name in ("access-request-added", "souldigger-activity-added"):
            events.connect(event_name, self.on_activity_changed)

        events.connect("souldigger-activity-seen", self.on_activity_seen)

    # Pieces #

    def _create_toolbar(self):

        toolbar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, margin_top=GAP)
        toolbar.append(new_label(_("Activity"), css_classes=("sd-person-title", "sd-own-profile-title")))

        line = Gtk.Box(spacing=8)
        selector, self.filter_buttons = selector_bar((
            ("all", _("All")),
            ("downloads", _("Downloads")),
            ("wishes", _("Wishes")),
            ("users", _("Users"))
        ), self.on_filter)
        line.append(selector)
        self.read_button = Gtk.Button(label=_("Mark all as read"), halign=Gtk.Align.END, hexpand=True)
        self.read_button.connect("clicked", self.bell.on_mark_all_read)
        line.append(self.read_button)
        toolbar.append(line)
        return toolbar

    @staticmethod
    def _create_card(title):
        """Returns (card, header, list): a box as those of the other pages, with rows that are clicked whole."""

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.START)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-headed")
        list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(list_box, "sd-activity-list")
        card.append(list_box)
        header, label = card_header(card, title)
        card.sd_title = label
        return card, header, list_box

    def _create_denied_card(self):

        card, header, self.denied_list = self._create_card(_("Uploads denied"))
        card.set_size_request(DENIED_WIDTH, -1)
        card.set_hexpand(False)  # or its labels would make it take half of the space there is left
        self.denied_note = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)
        header.append(self.denied_note)
        self.denied_list.connect("row-activated", self.on_row_activated)

        button = Gtk.Button(label=_("Show them all"), halign=Gtk.Align.END, margin_end=16, margin_top=4,
                            margin_bottom=16)
        button.connect("clicked", self.on_show_denied_history)
        card.append(button)
        return card

    def _create_day(self, _data):

        card, _header, list_box = self._create_card("")
        card.sd_list = list_box
        list_box.connect("row-activated", self.on_row_activated)
        return card

    def _create_row(self, data):

        item, _text = data
        kind = item["kind"]
        content = Gtk.Box(spacing=12)

        if kind == "done":
            tile = Cover(COVER_SIZE)
            tile.set_valign(Gtk.Align.CENTER)
            self._show_cover(tile, item)
        else:
            tile = Gtk.CenterBox(valign=Gtk.Align.CENTER)
            add_css_class(tile, "sd-activity-tile")
            icon = Gtk.Image(icon_name=self.bell.ICONS.get(kind, "sd-info-symbolic"))
            add_css_class(icon, "sd-t2")
            tile.set_center_widget(icon)

        dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.START)
        lead = Gtk.Overlay(child=tile, valign=Gtk.Align.CENTER)
        lead.add_overlay(dot)
        content.append(lead)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        title = full_text_when_cut(Gtk.Label(xalign=0, use_markup=True, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(title, "sd-body")
        texts.append(title)
        # What to do about an error is a sentence, and shows whole
        is_sentence = kind in {"disk", "backup", "data"}
        detail = new_label(css_classes=("sd-t2", "sd-small"), wrap=is_sentence)

        texts.append(readable_text(detail) if is_sentence else full_text_when_cut(detail))
        content.append(texts)

        when = Gtk.Label(xalign=1, width_chars=11)
        add_css_class(when, "sd-t3")
        add_css_class(when, "sd-small")

        row = Gtk.ListBoxRow(child=content)
        add_css_class(row, "sd-activity-page-row")
        action_text = self._get_action_text(item)

        if kind in FILTERS["users"]:
            add_person_menu(row, self.window.application, lambda: self._get_username(item))

        elif kind in {"done", "wish_done"}:
            add_context_click(row, partial(self._popup_album_menu, row, item["data"].get("path")))

        if action_text:
            button = Gtk.Button(label=action_text, valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda *_args: self.open_row(row))
            content.append(button)

        content.append(when)
        row.sd_title, row.sd_detail, row.sd_when, row.sd_dot = title, detail, when, dot
        return row

    def _create_person(self, _data):

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        line = Gtk.Box(spacing=8)
        title = full_text_when_cut(new_label(css_classes=("sd-body",), hexpand=True))
        when = new_label(css_classes=("sd-t3", "sd-small"), ellipsize=False)
        title.set_valign(Gtk.Align.BASELINE_FILL)
        when.set_valign(Gtk.Align.BASELINE_FILL)
        line.append(title)
        line.append(when)
        content.append(line)

        line = Gtk.Box(spacing=4)
        detail = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        detail.set_max_width_chars(36)  # a long title doesn't make the box wider
        more = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)
        line.append(detail)
        line.append(more)
        content.append(line)

        row = Gtk.ListBoxRow(child=content, tooltip_text=_("Open their profile"))
        add_css_class(row, "sd-activity-page-row")
        row.sd_title, row.sd_detail, row.sd_when, row.sd_more, row.sd_dot = title, detail, when, more, None
        row.sd_username = None
        add_person_menu(row, self.window.application, lambda: row.sd_username)
        return row

    def _popup_album_menu(self, row, folder_path, pos_x, pos_y):
        """Of an album that arrived, if it's in your collection already."""

        album = self.window.sd_users.own_profile.collection_page.get_folder_album(folder_path) if folder_path else None

        if album is None:
            return False

        group = Gio.SimpleActionGroup()
        menu = Gio.Menu()

        for name, text, callback in (
            ("album", _("Go to album"), lambda *_args: show_own_album(self.window, album)),
            ("show-shares", _("Show in Shared folders"), lambda *_args: show_in_shares(self.window, folder_path))
        ):
            action = Gio.SimpleAction(name=name)
            action.connect("activate", callback)
            group.add_action(action)
            menu_item = Gio.MenuItem.new(text, f"sdactivity.{name}")
            menu_item.set_icon(Gio.ThemedIcon.new(get_menu_icon(text)))
            menu.append_item(menu_item)

        row.insert_action_group("sdactivity", group)
        popup_menu_at(row, menu, pos_x, pos_y)
        return True

    @staticmethod
    def _get_username(item):
        """Whose the notice is. One about a request only says which one."""

        if item["kind"] != "request":
            return item["data"].get("user")

        if core.souldigger is None or core.souldigger.db is None:
            return None

        request = core.souldigger.db.get_access_request(item["data"].get("request_id", -1))
        return request["username"] if request is not None else None

    # What each row says #

    def _get_action_text(self, item):
        """The button of what waits for you to do something."""

        if item["kind"] == "request":
            return _("Reply") if self.bell.is_waiting(item) else None

        return {"wish": _("Open"), "access_granted": _("Download")}.get(item["kind"])

    def _get_row_text(self, item, text):
        """(markup, detail). The bell's own words, with what fits here and not there."""

        kind = item["kind"]
        data = item["data"]
        markup, line, _action = text

        if kind == "done":
            num_songs = data.get("num_songs", 0)

            if data.get("is_album"):
                parts = [_("Album finished")]

                if num_songs:
                    parts.append(ngettext("%(num)s song", "%(num)s songs", num_songs) % {"num": humanize(num_songs)})

            elif num_songs == 1:
                parts = [_("Song downloaded")]

            elif num_songs:
                parts = [ngettext("%(num)s song downloaded", "%(num)s songs downloaded", num_songs) % {
                    "num": humanize(num_songs)}]

            else:
                parts = [_("Download finished")]

            username, files, _song = self._get_album(item)

            if files:
                quality = format_album_quality(get_album_quality(files))

                if quality:
                    parts.append(quality)

            if username:
                parts.append(username)

            return f"<span weight='600'>{escape(data.get('title') or data.get('folder', ''))}</span>", " · ".join(parts)

        if kind == "wish" and data.get("users"):
            wish = f"<span weight='600'>{escape(data.get('label') or data.get('query', ''))}</span>"
            num_users = data["users"]
            return (_("Wish found: %s") % wish,
                    ngettext("%s user has it", "%s users have it", num_users) % humanize(num_users))

        if kind == "access_granted":
            return markup, _("You can download it now")

        if kind == "request" and core.souldigger is not None and core.souldigger.db is not None:
            request = core.souldigger.db.get_access_request(data.get("request_id", -1))

            if request is not None and request["message"]:
                return markup, " ".join(request["message"].split())

        if kind in {"disk", "backup", "data"}:
            markup, _separator, sentence = markup.partition("\n")
            return markup, unescape(sentence)

        # "5 minutes ago · open the conversation": here the time has its own column
        return markup, as_line_start(line.partition(" · ")[2])

    def _get_album(self, item):
        return self.albums.get(item["data"].get("path", "").rstrip("\\/"), (None, (), ""))

    def _show_cover(self, cover, item):

        folder_path = item["data"].get("path", "")
        _username, _files, song_path = self._get_album(item)

        if not item["data"].get("is_album"):
            cover.set_icon_name("sd-music-note-symbolic")

        if folder_path:
            cover.show_album(("activity", folder_path), LooseSong("", "", (folder_path,), song_path), self.covers)

    def _read_albums(self):
        """Who each folder came from and in what quality. Only the history knows it, not the notice."""

        self.albums = {}

        if core.activity is None or core.activity.db is None:
            return

        for row in core.activity.db.get_recent_download_paths():
            folder_path = os.path.dirname(row["local_path"])
            username, files, song_path = self.albums.get(folder_path, (row["username"], [], row["local_path"]))
            files.append((os.path.basename(row["local_path"]), unpack_quality(row["quality"])))
            # From several people: nobody in particular
            self.albums[folder_path] = (username if username == row["username"] else None, files, song_path)

    @staticmethod
    def _get_when(timestamp):
        """Under the name of its day, the hour is enough."""
        return as_line_start(format_time_ago(timestamp)) if get_days_ago(timestamp) == 0 else format_clock(timestamp)

    def _update_row(self, row, data):

        item, text = data
        markup, detail = self._get_row_text(item, text)
        row.sd_item_ids = {item["id"]}
        row.sd_kind = item["kind"]
        row.set_visible(self._is_shown(row))
        row.sd_action = text[2]
        row.sd_title.set_markup(markup)
        row.sd_detail.set_text(detail)
        row.sd_detail.set_visible(bool(detail))
        row.sd_when.set_text(self._get_when(item["time"]))
        self._set_seen(row, item["seen"])

    def _update_person(self, row, data):

        item, songs = data
        username = row.sd_username = item["data"].get("user", "")
        num_files = item["data"].get("files", 0)
        num_more = len(songs) - 1
        row.sd_item_ids = {item["id"], *item.get("also_ids", ())}
        row.sd_action = lambda: self.bell.show_person(username)
        row.sd_title.set_text(username)
        row.sd_detail.set_text(songs[0] if songs else as_line_start(
            ngettext("shares %(num)s file", "shares %(num)s files", num_files) % {"num": humanize(num_files)}))
        row.sd_more.set_text(_("and %s more") % humanize(num_more) if num_more > 0 else "")
        row.sd_more.set_visible(num_more > 0)
        row.sd_detail.set_hexpand(num_more <= 0)
        row.sd_when.set_text(self._get_when(item["time"]))

    @staticmethod
    def _set_seen(row, is_seen):

        row.sd_is_seen = is_seen
        (remove_css_class if is_seen else add_css_class)(row.sd_dot, "sd-unseen-dot")

    # Showing #

    def show(self):

        chrome = self.window.sd_chrome
        chrome.register_overlay_place("activity", _("Activity"), self.get_place_state, self.show_place_state)
        self.refresh()
        self.is_filled = True
        self.scrolled.get_vadjustment().set_value(0)
        chrome.show_settings(self.widget, name="activity")

    def get_place_state(self):
        return self.filter_id, self.scrolled.get_vadjustment().get_value()

    def show_place_state(self, state):

        filter_id, position = state or ("all", 0)
        self.show()
        self.on_filter(None, filter_id)
        # Once there are rows to go down
        idle_add(self.scrolled.get_vadjustment().set_value, position)

    def on_map(self, *_args):

        if not self.is_filled:
            # What came behind another page, and the hours
            self.refresh()

        self.is_filled = False
        self._mark_noticed()

    @staticmethod
    def _mark_noticed():

        if core.activity is not None:
            core.activity.mark_noticed()
            # They have no dot of their own here, and seeing them is all there is to do
            core.activity.mark_seen(
                [item["id"] for item in core.activity.get_items() if item["kind"] == "leech" and not item["seen"]])

    def on_activity_changed(self, *_args):
        if self.widget.get_mapped():
            self.refresh()
            self._mark_noticed()

    def on_activity_seen(self, *_args):

        if not self.widget.get_mapped() or core.activity is None:
            return

        seen_ids = {item["id"] for item in core.activity.get_items() if item["seen"]}

        for row in self._get_rows():
            self._set_seen(row, seen_ids.issuperset(row.sd_item_ids))

        self._update_read_button(core.activity.get_items())

    def on_width(self, width):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        is_wide = width >= SIDE_BY_SIDE_WIDTH * get_ui_scale()
        orientation = Gtk.Orientation.HORIZONTAL if is_wide else Gtk.Orientation.VERTICAL

        if self.columns.get_orientation() != orientation:
            self.columns.set_orientation(orientation)

    def _get_rows(self):

        for card in self.days_box:
            index = 0

            while (row := card.sd_list.get_row_at_index(index)) is not None:
                yield row
                index += 1

    def _update_read_button(self, items):
        self.read_button.set_sensitive(any(not item["seen"] for item in items))

    def refresh(self):

        if self.fill_id is not None:
            GLib.source_remove(self.fill_id)
            self.fill_id = None

        items = core.activity.get_items() if core.activity is not None else []
        self._read_albums()
        self._update_read_button(items)
        self._fill_denied([item for item in items if item["kind"] == "leech"])

        days = {}

        for item in items:
            text = self.bell.get_item_text(item) if item["kind"] != "leech" else None

            if text is not None:
                days.setdefault(format_day_heading(item["time"]), []).append((item, text))

        self._forget_days(days)
        filling = self._fill_days(days)

        def fill_some(num_rows):

            for _new_row in filling:
                num_rows -= 1

                if not num_rows:
                    return True

            self._apply_filter()
            return False

        def fill_next():
            self.fill_id = idle_add(fill_next) if fill_some(NUM_NEXT_ROWS) else None

        if fill_some(NUM_FIRST_ROWS):
            self._apply_filter()
            self.fill_id = idle_add(fill_next)

    def _forget_days(self, days):

        for card in list(self.days_box):
            if card.sd_key not in days:
                self.days_box.remove(card)
                release_page(card)

    def _fill_days(self, days):

        cards = {card.sd_key: card for card in self.days_box}
        previous = None

        for day, group in days.items():
            card = cards.get(day)

            if card is None:
                card = self._create_day(None)
                card.sd_key = day
                card.sd_title.set_text(day)
                self.days_box.insert_child_after(card, previous)

            elif card.get_prev_sibling() is not previous:
                self.days_box.reorder_child_after(card, previous)

            previous = card
            # Another key once it's answered: its button goes away
            yield from sync_list(card.sd_list, [
                ((item["id"], self._get_action_text(item)), self._create_row, self._update_row, (item, text))
                for item, text in group])

    def _fill_denied(self, items):

        self.denied_card.set_visible(bool(items))

        if not items:
            return

        day = format_day_heading(items[0]["time"])
        people = {}

        for item in items:
            if format_day_heading(item["time"]) != day:
                break

            if (username := item["data"].get("user")) in people:
                people[username].setdefault("also_ids", []).append(item["id"])
            else:
                people[username] = item

        num_people = ngettext("%(num)s user", "%(num)s users", len(people)) % {"num": humanize(len(people))}
        self.denied_note.set_text(f"{day} · {num_people}")

        for _new_row in sync_list(self.denied_list, [
                (item["id"], self._create_person, self._update_person,
                 (item, get_refused_songs(item["data"].get("user", ""), item["time"])))
                for item in list(people.values())[:MAX_DENIED]]):
            pass

    def on_filter(self, _button, filter_id):

        self.filter_id = filter_id

        for button_id, button in self.filter_buttons.items():
            button.set_active(button_id == filter_id)

        self._apply_filter()
        self.scrolled.get_vadjustment().set_value(0)

    def _is_shown(self, row):
        return FILTERS[self.filter_id] is None or row.sd_kind in FILTERS[self.filter_id]

    def _apply_filter(self):

        has_rows = False

        for card in self.days_box:
            is_shown = False
            index = 0

            while (row := card.sd_list.get_row_at_index(index)) is not None:
                is_visible = self._is_shown(row)
                row.set_visible(is_visible)
                is_shown = is_shown or is_visible
                index += 1

            card.set_visible(is_shown)
            has_rows = has_rows or is_shown

        self.empty_card.set_visible(not has_rows)

        if not has_rows:
            kinds = FILTERS[self.filter_id]
            clear_box(self.empty_card)
            text = _("Requests, found wishes, finished albums and messages from while you were away stay here for 30 "
                     "days.") if kinds is None else ""
            self.window.sd_users.own_profile.fill_empty_box(
                self.empty_card, "sd-activity-symbolic",
                _("Nothing new") if kinds is None else _("Nothing in the last 30 days"), text, is_large=True)

    # Clicks #

    def on_row_activated(self, _list_box, row):
        self.open_row(row)

    @staticmethod
    def open_row(row):

        if core.activity is not None and not getattr(row, "sd_is_seen", True):
            core.activity.mark_seen(row.sd_item_ids)

        if row.sd_action is not None:
            row.sd_action()

    def on_show_denied_history(self, *_args):
        self.bell.show_denied()
