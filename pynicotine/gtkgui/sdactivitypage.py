# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Activity: the page behind the bell. What happened to you in the last 30 days, day by day, with what you can do about
each thing. History is another thing: every file that went up or down."""

import time

from functools import partial
from html import escape

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdactivitytile import ActivityTiles
from pynicotine.gtkgui.sdbell import get_refused_songs
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import selector_bar
from pynicotine.gtkgui.sdopen import show_in_shares
from pynicotine.gtkgui.sdopen import show_own_album
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import StickyColumn
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_clock
from pynicotine.sddates import format_day_heading
from pynicotine.sddates import format_long_day_month
from pynicotine.sddates import format_time_ago
from pynicotine.sddates import get_days_ago
from pynicotine.sddates import get_weekday_name
from pynicotine.sdsongs import get_album_quality
from pynicotine.utils import humanize

CONTENT_WIDTH = 1000
DAY_WIDTH = 128
SIDE_BY_SIDE_WIDTH = 760     # with less, each day goes above its box
TILE_SIZE = 40
MAX_NAMES = 4                # of the people of a day without uploads. History has them all
NUM_FIRST_ROWS = 20          # more than fit in the window. The rest come a few at a time, without holding it up
NUM_NEXT_ROWS = 4

FILTERS = {
    "all": None,
    "downloads": {"done", "wish_done", "check", "disk"},
    "wishes": {"wish", "wish_done", "music"},
    "users": {"request", "locked_download", "access_granted", "pm", "follow", "leech"}
}
PERSON_KINDS = {"request", "locked_download", "access_granted", "pm", "follow"}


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
        self.is_side_by_side = True
        self.tiles = ActivityTiles(TILE_SIZE, bell.ICONS)
        self.is_filled = False

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, margin_start=EDGE, margin_end=EDGE,
                              hexpand=True, vexpand=True)
        self.widget.append(Clamp(self._create_toolbar(), CONTENT_WIDTH))

        # One column: everything in the order it happened, as an agenda
        self.empty_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.empty_card, "sd-card")
        add_css_class(self.empty_card, "sd-activity-empty")
        self.days_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, hexpand=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.START, margin_bottom=GAP)
        content.append(self.empty_card)
        content.append(self.days_box)
        self.filter_buttons["all"].set_active(True)

        self.scrolled = Gtk.ScrolledWindow(
            child=Clamp(AdaptiveWidth(content, 480, self.on_width), CONTENT_WIDTH),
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
    def _create_day_title(timestamp):

        title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        date = time.localtime(timestamp)
        name = format_day_heading(timestamp) if get_days_ago(timestamp) < 2 else get_weekday_name(date.tm_wday)
        title.append(new_label(name, css_classes=("sd-activity-day",)))
        title.append(new_label(format_long_day_month(date.tm_mday, date.tm_mon - 1), css_classes=("sd-t2", "sd-small")))
        return title

    def _create_day(self, timestamp):
        """The day on the left, in sight while its box goes by, and on the right the box with what happened."""

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(list_box, "sd-activity-list")
        list_box.set_header_func(self._set_line)
        list_box.connect("row-activated", self.on_row_activated)
        set_name(list_box, format_day_heading(timestamp))
        card.append(list_box)

        # Level with the first line of its box
        title = self._create_day_title(timestamp)
        title.set_margin_top(8)
        title.set_size_request(DAY_WIDTH, -1)
        side_title = StickyColumn(title, self.scrolled)
        side_title.set_halign(Gtk.Align.START)

        # Not in a box side by side: it asks how wide each thing is for a height, and the texts in several lines were
        # left without room
        beside = Gtk.Overlay(child=card)
        beside.add_overlay(side_title)

        day = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        day.sd_top_title, day.sd_side_title, day.sd_card = self._create_day_title(timestamp), side_title, card
        day.sd_list = list_box
        day.append(day.sd_top_title)
        day.append(beside)
        self._arrange_day(day)
        return day

    def _arrange_day(self, day):

        day.sd_top_title.set_visible(not self.is_side_by_side)
        day.sd_side_title.set_visible(self.is_side_by_side)
        day.sd_card.set_margin_start(DAY_WIDTH + 16 if self.is_side_by_side else 0)

    def _set_line(self, row, previous_row):

        if previous_row is None:
            row.set_header(None)

        elif row.get_header() is None:
            row.set_header(self.tiles.create_line())

    def _create_row(self, item):

        kind = item["kind"]
        content = Gtk.Box(spacing=12)

        lead, dot = self.tiles.create(item)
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

        # As wide as the longest one, so the buttons before it are in a column
        when = Gtk.Label(xalign=1, width_chars=len(format_time_ago(time.time() - 59 * 60)))
        add_css_class(when, "sd-t3")
        add_css_class(when, "sd-small")

        row = Gtk.ListBoxRow(child=content)
        add_css_class(row, "sd-activity-page-row")

        if kind in PERSON_KINDS:
            add_person_menu(row, self.window.application, lambda: self._get_username(item))

        elif kind in {"done", "wish_done"}:
            add_context_click(row, partial(self._popup_album_menu, row, item["data"].get("path")))

        action_text = {"request": _("Reply"), "wish": _("Open"), "access_granted": _("Download"), "pm": _("Open"),
                       "leech": _("Open")}.get(kind)
        row.sd_button = None

        if action_text:
            row.sd_button = Gtk.Button(label=action_text, valign=Gtk.Align.CENTER)
            row.sd_button.connect("clicked", lambda *_args: self.open_row(row))
            content.append(row.sd_button)

        content.append(when)
        row.sd_title, row.sd_detail, row.sd_when, row.sd_dot = title, detail, when, dot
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

    def _get_username(self, item):
        """Whose the notice is. One about a request only says which one."""

        if item["kind"] != "request":
            return item["data"].get("user")

        request = self.bell.get_request(item)
        return request["username"] if request is not None else None

    # What each row says #

    def _get_row_text(self, item):
        """(markup, detail). The bell's own words, with what fits here and not there."""

        kind = item["kind"]
        data = item["data"]

        def bold(text):
            return f"<span weight='600'>{escape(str(text))}</span>"

        def quoted(text):
            return escape(_("“%s”") % text)

        if (request := self.bell.get_request(item)) is not None:
            text = (_("%(user)s asks you for access to %(item)s") if request["state"] == "pending"
                    else _("%(user)s asked you for access to %(item)s"))
            return text % {"user": bold(request["username"]),
                           "item": quoted(self.bell.get_request_title(item, request))}, self._get_request_state(request)

        if kind == "access_granted":
            return _("%(user)s unlocked %(folder)s for you") % {
                "user": bold(data.get("user", "")), "folder": quoted(data.get("folder", ""))
            }, _("You can download it now")

        name, detail = self.bell.get_short_text(item)

        if kind == "wish" and (num_users := data.get("users")):
            return (_("Wish found: %s") % bold(name),
                    ngettext("%s user has it", "%s users have it", num_users) % humanize(num_users))

        if kind == "done":
            parts = [detail]
            num_songs = data.get("num_songs", 0)

            if data.get("is_album") and num_songs:
                parts.append(ngettext("%(num)s song", "%(num)s songs", num_songs) % {"num": humanize(num_songs)})

            username, files, _song = self.tiles.get_album(item)

            if files:
                parts.append(format_album_quality(get_album_quality(files)))

            parts.append(username)
            detail = " · ".join(part for part in parts if part)

        return bold(name), detail

    @staticmethod
    def _get_request_state(request):
        """What they told you, while it waits, or what you answered."""

        if request["state"] == "pending":
            return " ".join((request["message"] or "").split()) or _("Waiting for your answer")

        if request["state"] == "expired":
            return _("You didn't answer in time")

        results = {row["result"] for row in core.souldigger.db.get_access_request_items(request["id"])}

        if results == {"granted"}:
            return _("You gave them access")

        return _("You gave them access to a part") if "granted" in results else _("You didn't give them access")

    @staticmethod
    def _get_denied_text(items):
        """(markup, detail) of the uploads denied of a day: to whom, or to only one, what they wanted."""

        def bold(text):
            return f"<span weight='600'>{escape(text)}</span>"

        names = list(dict.fromkeys(item["data"].get("user", "") for item in items))

        if len(names) > 1:
            who = ngettext("%(num)s user", "%(num)s users", len(names)) % {"num": humanize(len(names))}
        else:
            who = names[0]
            num_files = items[0]["data"].get("files", 0)
            names = get_refused_songs(who, items[0]["time"]) or [as_line_start(
                ngettext("shares %(num)s file", "shares %(num)s files", num_files) % {"num": humanize(num_files)})]

        detail = ", ".join(names[:MAX_NAMES])

        if len(names) > MAX_NAMES:
            detail += " " + _("and %s more") % humanize(len(names) - MAX_NAMES)

        return escape(_("Uploads denied to %s")) % bold(who), detail

    @staticmethod
    def _get_when(timestamp):
        """Under the name of its day, the hour is enough."""
        return as_line_start(format_time_ago(timestamp)) if get_days_ago(timestamp) == 0 else format_clock(timestamp)

    def _update_row(self, row, item):

        self._set_row(row, item, *self._get_row_text(item))
        row.sd_item_ids = self.bell.get_ids(item)

        if row.sd_button is not None:
            row.sd_button.set_visible(self.bell.is_waiting(item))

        self._set_seen(row, item["seen"])

    def _update_denied(self, row, items):

        markup, detail = self._get_denied_text(items)
        self._set_row(row, items[0], markup, detail)
        row.sd_item_ids = {item["id"] for item in items}
        num_people = len({item["data"].get("user") for item in items})
        row.sd_button.set_label(ngettext("Show it", "Show them", num_people))
        # Seeing them is all there is to do: without a dot
        self._set_seen(row, True)

    def _set_row(self, row, item, markup, detail):

        row.sd_kind = item["kind"]
        row.sd_action = self.bell.get_action(item)
        row.set_visible(self._is_shown(row))
        row.sd_title.set_markup(markup)
        row.sd_detail.set_text(detail)
        row.sd_detail.set_visible(bool(detail))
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

        items = self.bell.get_items()
        seen_ids = {item["id"] for item in items if item["seen"]}

        for row in self._get_rows():
            if row.sd_kind == "leech":
                continue

            is_seen = seen_ids.issuperset(row.sd_item_ids)
            self._set_seen(row, is_seen)

            if is_seen and row.sd_kind in {"wish", "access_granted"}:
                row.sd_button.set_visible(False)

        self._update_read_button(items)

    def on_width(self, width):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        is_side_by_side = width >= SIDE_BY_SIDE_WIDTH * get_ui_scale()

        if is_side_by_side != self.is_side_by_side:
            self.is_side_by_side = is_side_by_side

            for day in self.days_box:
                self._arrange_day(day)

    def _get_rows(self):

        for card in self.days_box:
            index = 0

            while (row := card.sd_list.get_row_at_index(index)) is not None:
                yield row
                index += 1

    def _update_read_button(self, items):
        self.read_button.set_sensitive(self.bell.has_unseen(items))

    def refresh(self):

        if self.fill_id is not None:
            GLib.source_remove(self.fill_id)
            self.fill_id = None

        items = self.bell.get_items()
        self.tiles.read_albums()
        self._update_read_button(items)
        days = {}

        for item in items:
            if self.bell.get_action(item) is not None:
                rows, denied = days.setdefault(format_day_heading(item["time"]), ([], []))
                (denied if item["kind"] == "leech" else rows).append(item)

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

        for day, (rows, denied) in days.items():
            card = cards.get(day)

            if card is None:
                card = self._create_day((rows or denied)[0]["time"])
                card.sd_key = day
                self.days_box.insert_child_after(card, previous)

            elif card.get_prev_sibling() is not previous:
                self.days_box.reorder_child_after(card, previous)

            previous = card
            rows = [((item["id"],), self._create_row, self._update_row, item) for item in rows]

            if denied:
                # At the end: they pile up and matter least
                rows.append((("denied",), lambda items: self._create_row(items[0]), self._update_denied, denied))

            yield from sync_list(card.sd_list, rows)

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

    def open_row(self, row):

        if not getattr(row, "sd_is_seen", True):
            self.bell.mark_seen(row.sd_item_ids)

        if row.sd_action is not None:
            row.sd_action()
