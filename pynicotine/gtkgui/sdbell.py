# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bell: a short panel with what matters most. All of it, with more detail, is on its page (sdactivitypage.py)."""

import os
import time

from functools import partial

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.widgets.sdnote import open_folder
from pynicotine.sdactivity import is_do_not_disturb
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.gtkgui.sdlayout import animated_icon
from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_day_heading
from pynicotine.sddates import format_time_ago
from pynicotine.sddates import get_days_ago
from pynicotine.sdmissing import get_search_text
from pynicotine.sdsongs import get_song_title
from pynicotine.search import SearchMode
from pynicotine.utils import humanize
from pynicotine.transfers import TransferStatus
from pynicotine.utils import encode_path
from pynicotine.utils import open_uri


def get_refused_songs(username, timestamp):
    """The songs a person who doesn't share asked for on the day of the notice (the notice is once a day)."""

    database = core.souldigger.db if core.souldigger is not None else None

    if not username or database is None or not database.is_open:
        return []

    day = time.localtime(timestamp)
    since = int(time.mktime((day.tm_year, day.tm_mon, day.tm_mday, 0, 0, 0, 0, 0, -1)))
    until = int(time.mktime((day.tm_year, day.tm_mon, day.tm_mday + 1, 0, 0, 0, 0, 0, -1)))
    songs = []

    for virtual_path in database.get_refused_uploads(username, since, until):
        song = get_song_title(virtual_path)

        if song not in songs:
            songs.append(song)

    return songs


# How long the bell swings (the CSS animation sd-bell-ring lasts the same)
RING_MS = 600

# What the panel shows: it's a glance, not the list. What waits for you never leaves out all the rest
MAX_NOTICES = 5
MIN_NEWS = 2
TILE_SIZE = 32
ALBUM_SEPARATOR = " — "


def keep_or_create(box, rows):
    """Leaves in the box the rows (key, create, update, data), in their order, and gives each one it has to make, so
    whoever fills it can stop there and go on later. The rows that are already there stay, with what changed in them:
    made again, the list would lose its place and the row under the pointer."""

    old_rows = {}
    child = box.get_first_child()

    while child is not None:
        old_rows[child.sd_key] = child
        child = child.get_next_sibling()

    for key in old_rows.keys() - {row[0] for row in rows}:
        old_row = old_rows.pop(key)
        box.remove(old_row)
        release_page(old_row)

    previous = None

    for key, create, update, data in rows:
        row = old_rows.get(key)
        is_new = row is None

        if is_new:
            row = create(data)
            row.sd_key = key
            box.insert_child_after(row, previous)

        elif row.get_prev_sibling() is not previous:
            box.reorder_child_after(row, previous)

        if update is not None:
            update(row, data)

        previous = row

        if is_new:
            yield row


class ActivityBell:
    """A bell with a dot when something came since you last opened it, and the list of the last 30 days."""

    # The same icon as the kind's switch in Settings › Notifications, one Fluent family. Uploads denied are a person
    # prohibited, not the ⊘ that marks a banned person in Social
    ICONS = {
        "request": "sd-fl-lock-shield-symbolic",
        "locked_download": "sd-fl-lock-shield-symbolic",
        "access_granted": "sd-lock-open-symbolic",
        "wish": "sd-fl-star-emphasis-symbolic",
        "wish_done": "sd-fl-star-emphasis-symbolic",
        "done": "sd-fl-album-symbolic",
        "music": "sd-music-note-symbolic",
        "check": "sd-fl-document-error-symbolic",
        "pm": "sd-fl-mail-symbolic",
        "follow": "sd-person-add-symbolic",
        "version": "sd-fl-arrow-circle-up-symbolic",
        "leech": "sd-fl-person-prohibited-symbolic",
        "backup": "sd-error-circle-symbolic",
        "disk": "sd-error-circle-symbolic",
        "data": "sd-error-circle-symbolic"
    }

    def __init__(self, window):

        self.window = window
        self.update_timer_id = None
        self.page = None
        self.tiles = None
        self.is_filled = False

        self.dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.START, visible=False)
        add_css_class(self.dot, "sd-bell-dot")

        # The overlay as big as the icon, not the button: the dot sits on the bell's corner, like WinUI's InfoBadge,
        # instead of floating at the corner of the button
        self.bell_image = Gtk.Image(icon_name="sd-activity-symbolic")
        add_css_class(self.bell_image, "sd-anim-bell-shape")
        overlay = Gtk.Overlay(child=self.bell_image, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        overlay.add_overlay(self.dot)
        self.ring_timer_id = None

        # Its right edge lines up with the bell, so it doesn't touch the edge of the window
        self.popover = Gtk.Popover(has_arrow=False, halign=Gtk.Align.END)
        set_flyout_gap(self.popover)
        add_css_class(self.popover, "sd-activity-popover")
        self.popover.connect("notify::visible", self.on_popover_visible)

        self.button = Gtk.MenuButton(child=animated_icon(overlay, "sd-anim-bell"), tooltip_text=_("Activity"),
                                     popover=self.popover)
        add_css_class(self.button, "sd-icon-button")

        # Filled before it shows, so it comes out at its size
        self.button.set_create_popup_func(self.on_button_opening)

        # The bell swings once, less each time, when the pointer comes in (not while it stays). Only the bell moves; the
        # dot of new things stays in its corner, like WinUI's InfoBadge
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self.on_bell_hovered)
        self.button.add_controller(motion)

        # As wide as the flyouts of Wishes and Filters, and as tall as its notices, up to a limit
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=360)
        header = Gtk.Box(spacing=8, margin_start=16, margin_end=8, margin_top=8, margin_bottom=8)
        title = Gtk.Label(label=_("Activity"), xalign=0, hexpand=True)
        add_css_class(title, "sd-body-strong")
        self.all_button = Gtk.Button(label=_("Show everything"), valign=Gtk.Align.CENTER)
        self.all_button.connect("clicked", self.on_show_all)
        self.read_button = Gtk.Button(icon_name="sd-checkmark-symbolic", valign=Gtk.Align.CENTER,
                                      tooltip_text=_("Mark all as read"))
        set_name(self.read_button, _("Mark all as read"))
        add_css_class(self.read_button, "flat")
        add_css_class(self.read_button, "sd-icon-button")
        self.read_button.connect("clicked", self.on_mark_all_read)
        header.append(title)
        header.append(self.all_button)
        header.append(self.read_button)

        # Do not disturb at hand, as in the Windows 11 notification center. It's full of accent while it's on, and the
        # bell of the top bar is crossed out, so it isn't left on without noticing
        self.dnd_button = Gtk.ToggleButton(icon_name="sd-alert-off-symbolic", valign=Gtk.Align.CENTER,
                                           tooltip_text=_("Do not disturb"))
        set_name(self.dnd_button, _("Do not disturb"))
        add_css_class(self.dnd_button, "flat")
        add_css_class(self.dnd_button, "sd-icon-button")
        self.dnd_button.connect("toggled", self.on_dnd_toggled)
        header.append(self.dnd_button)

        # The list scrolls under a line, so it's clear what stays and what moves
        box.append(header)
        line = Gtk.Separator()
        add_css_class(line, "sd-activity-line")
        box.append(line)

        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=4, margin_end=4,
                                margin_top=8, margin_bottom=4)
        self.scrolled = Gtk.ScrolledWindow(child=self.list_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           propagate_natural_height=True,
                                           max_content_height=round(520 * get_ui_scale()))
        box.append(self.scrolled)

        self.popover.set_child(box)

        for event_name, callback in (
            ("access-request-added", self.on_activity_changed),
            ("souldigger-activity-added", self.on_activity_changed),
            ("souldigger-activity-seen", self.on_activity_seen),
            ("start", self.on_activity_changed)
        ):
            events.connect(event_name, callback)

    def on_bell_hovered(self, *_args):

        # Crossed out with "Do not disturb" it stays still: it's silenced
        if self.ring_timer_id is not None or is_do_not_disturb() or not animations_enabled():
            return

        add_css_class(self.bell_image, "sd-ring")
        self.ring_timer_id = GLib.timeout_add(RING_MS, self._stop_ring)

    def _stop_ring(self):
        remove_css_class(self.bell_image, "sd-ring")
        self.ring_timer_id = None
        return False

    def on_activity_changed(self, *_args):

        if self.update_timer_id is None:
            self.update_timer_id = GLib.timeout_add(200, self.update)

    def on_chats_changed(self):
        """A private message arrived or was read. The bell doesn't light up for it: Social does already."""

        self.on_activity_changed()

        if self.page is not None:
            self.page.on_activity_changed()

    def get_items(self):
        """What there is to show, the newest first: the notices, and the conversations with messages you haven't read,
        one each and until you read them, whatever you do with the rest."""

        items = core.activity.get_items() if core.activity is not None else []

        unread = {username: (moment, message, count)
                  for username, moment, message, count in self.window.sd_chrome.chat_sidebar.get_unread()}
        chats = {}
        others = []

        for item in items:
            username = item["data"].get("user")

            if item["kind"] != "pm":
                others.append(item)

            elif username in unread:
                # It arrived while you were away: the conversation says it better
                chats.setdefault(username, []).append(item)

            else:
                others.append({**item, "seen": True})

        for username, (moment, message, count) in unread.items():
            old_items = chats.get(username, [])
            moment = moment or (old_items[0]["time"] if old_items else time.time())
            others.append({"id": ("pm", username), "time": moment, "kind": "pm", "seen": False, "is_unread_chat": True,
                           "also_ids": [item["id"] for item in old_items],
                           "data": {"user": username, "count": count, "message": message}})

        if unread:
            others.sort(key=lambda item: -item["time"])

        return others

    @staticmethod
    def get_ids(item):
        return {item["id"], *item.get("also_ids", ())}

    @staticmethod
    def has_unseen(items):
        """Something for "Mark all as read". A message is read in its conversation."""
        return any(not item["seen"] and not item.get("is_unread_chat") for item in items)

    @staticmethod
    def mark_seen(item_ids):

        if core.activity is not None:
            core.activity.mark_seen(item_id for item_id in item_ids if isinstance(item_id, int))

    def on_activity_seen(self, *_args):
        """What was read loses its dot, and nothing else moves."""

        items = self.get_items()
        seen_ids = {item["id"] for item in items if item["seen"]}

        for button in self._get_item_buttons():
            self._set_dot(button, seen_ids.issuperset(button.sd_item_ids))

        self.read_button.set_sensitive(self.has_unseen(items))

        self.update_button()

    def update(self, *_args):

        self.update_timer_id = None
        self.update_button()

        if self.popover.get_visible():
            self.populate()

        return False

    def update_button(self):

        is_open = self.popover.get_visible()

        if is_open and core.activity is not None:
            # In front of you, also what comes while the list is open
            core.activity.mark_noticed()

        num_new = core.activity.count_new() if core.activity is not None else 0

        is_dnd = is_do_not_disturb()
        tooltip = (ngettext("Activity: %s new", "Activity: %s new", num_new) % humanize(num_new)
                   if num_new else _("Activity"))

        if is_dnd:
            tooltip += " · " + _("Do not disturb")

        self.dot.set_visible(num_new > 0)
        self.bell_image.set_from_icon_name("sd-alert-off-symbolic" if is_dnd else "sd-activity-symbolic")
        self.button.set_tooltip_text(tooltip)

        if self.dnd_button.get_active() != is_dnd:
            self.dnd_button.set_active(is_dnd)

    def on_dnd_toggled(self, *_args):

        is_dnd = self.dnd_button.get_active()

        if is_dnd == is_do_not_disturb():
            return

        config.sections["notifications"]["sd_dnd"] = is_dnd
        config.write_configuration()
        self.update()

        # Settings › Notifications shows the same switch
        settings = getattr(self.window.application, "sd_settings", None)

        if settings is not None:
            settings.update_values()

    def on_button_opening(self, *_args):
        self.populate()
        self.is_filled = True

    def on_popover_visible(self, *_args):

        if not self.popover.get_visible():
            return

        self.update_button()

        if not self.is_filled:
            # Opened without its button
            self.populate()

        self.is_filled = False

    def on_show_all(self, *_args):
        self.popover.popdown()
        self.show_page()

    def show_page(self):
        """The page with all the activity, in the place of the content, as your profile."""

        if self.page is None:
            from pynicotine.gtkgui.sdactivitypage import ActivityPage  # pylint: disable=import-outside-toplevel
            self.page = ActivityPage(self)

        self.page.show()

    def show_denied(self):
        """All of them, one by one and with what they wanted, are in History."""
        self.window.sd_users.show_transfer_history("up", only_refused=True)

    def on_mark_all_read(self, *_args):
        core.activity.mark_all_seen()

    def populate(self):

        items = self.get_items()
        self.read_button.set_sensitive(self.has_unseen(items))
        self.read_button.set_visible(bool(items))
        self.all_button.set_visible(bool(items))
        waiting, news = self.get_summary(items)
        rows = []

        if any(line["item"]["kind"] == "done" for line in news):
            self._get_tiles().read_albums()

        for title, lines in ((_("Waiting for you"), waiting), (_("Latest news"), news)):
            if waiting and news:
                rows.append((("title", title), self._create_title, None, title))

            for index, line in enumerate(lines):
                if index:
                    rows.append((("line", line["key"]), self._create_line, None, None))

                rows.append((line["key"], self._create_item, self._update_item, line))

        if not rows:
            rows.append((("empty",), self._create_empty, None, None))

        for _new_row in keep_or_create(self.list_box, rows):
            pass

    def _get_tiles(self):

        if self.tiles is None:
            from pynicotine.gtkgui.sdactivitytile import ActivityTiles  # pylint: disable=import-outside-toplevel
            self.tiles = ActivityTiles(TILE_SIZE, self.ICONS)

        return self.tiles

    def get_summary(self, items):
        """The lines of the panel, the newest first: (what waits for you to do something, the rest). The albums of an
        artist are one line, and so are who started following you on a day and the uploads denied of the last one, as
        they pile up."""

        groups = {}
        last_denied = next((item["time"] for item in items if item["kind"] == "leech"), 0)

        for item in items:
            if item["kind"] == "leech":
                if (time.time() - last_denied >= 24 * 60 * 60
                        or format_day_heading(item["time"]) != format_day_heading(last_denied)):
                    continue

                key = ("denied",)

            elif self.get_action(item) is None:
                continue

            elif artist := self._get_album_artist(item):
                key = ("albums", artist, format_day_heading(item["time"]))

            elif item["kind"] == "follow":
                key = ("followers", format_day_heading(item["time"]))

            else:
                key = ("item", item["id"])

            groups.setdefault(key, []).append(item)

        waiting = [key for key, group in groups.items() if self.is_waiting(group[0])]
        news = [key for key in groups if key not in waiting]
        waiting = waiting[:MAX_NOTICES - min(MIN_NEWS, len(news))]
        return tuple([self._sum_up(key, groups[key]) for key in keys]
                     for keys in (waiting, news[:MAX_NOTICES - len(waiting)]))

    @staticmethod
    def is_waiting(item):
        """There's something for you to do: a request without an answer, a message you haven't read, or what you were
        after and haven't seen."""

        if item.get("is_unread_chat"):
            return True

        if item["kind"] in {"wish", "access_granted"}:
            return not item["seen"]

        request = ActivityBell.get_request(item)
        return request is not None and request["state"] == "pending"

    @staticmethod
    def _get_album_artist(item):

        if item["kind"] != "done" or not item["data"].get("is_album"):
            return None

        artist, separator, _album = item["data"].get("title", "").partition(ALBUM_SEPARATOR)
        return artist if separator else None

    def _sum_up(self, key, group):
        """A line: {key, item (the last one of the group), ids, is_seen, name, detail, action}."""

        item = group[0]
        line = {"item": item, "ids": {item_id for item in group for item_id in self.get_ids(item)},
                "is_seen": all(item["seen"] for item in group)}

        if key[0] == "denied":
            names = list(dict.fromkeys(item["data"].get("user", "") for item in group))
            name = names[0] if len(names) == 1 else ngettext("%(num)s user", "%(num)s users", len(names)) % {
                "num": humanize(len(names))}
            return {**line, "key": key, "name": name, "action": self.show_denied, "detail": ngettext(
                "Uploads denied · doesn't share", "Uploads denied · they don't share", len(names))}

        if len(group) == 1:
            name, detail = self.get_short_text(item)
            return {**line, "key": ("item", item["id"]), "name": name, "detail": detail,
                    "action": self.get_action(item)}

        if key[0] == "followers":
            names = list(dict.fromkeys(item["data"].get("user", "") for item in group))
            name = ", ".join(names[:2])

            if len(names) > 2:
                name = _("%(item)s and %(num)s more") % {"item": name, "num": humanize(len(names) - 2)}

            return {**line, "key": key, "name": name, "detail": _("They started following you"),
                    "action": self.show_page}

        names = [item["data"]["title"].partition(ALBUM_SEPARATOR)[2] for item in group]
        finished = ngettext("%(num)s album finished", "%(num)s albums finished", len(group)) % {
            "num": humanize(len(group))}
        return {**line, "key": key, "name": key[1], "detail": f"{finished} · {', '.join(names)}",
                "action": self.show_page}

    @staticmethod
    def _create_title(title):
        return new_label(title, css_classes=("sd-t2", "sd-small", "sd-activity-group"))

    def _create_line(self, _data):
        return self._get_tiles().create_line()

    @staticmethod
    def _create_empty(_data):

        # From the left and only as tall as its text, as Wishes without wishes. Without an icon: the button that
        # opens it, right above, already is the bell
        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=12, margin_end=12,
                        margin_top=12, margin_bottom=8)
        empty.append(new_label(_("Nothing new"), css_classes=("sd-body-strong",)))
        empty_text = new_label(_("Requests, found wishes, finished albums and messages from while you were "
                                 "away stay here for 30 days."), css_classes=("sd-t2",), wrap=True)
        empty_text.set_max_width_chars(30)
        empty.append(empty_text)
        return empty

    def _create_item(self, line):
        """The row of a notice, without its texts (_update_item)."""

        row = Gtk.Box(spacing=12)
        button = Gtk.Button(child=row)
        add_css_class(button, "flat")
        add_css_class(button, "sd-activity-item")
        lead, button.sd_dot = self._get_tiles().create(line["item"])
        row.append(lead)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        first_line = Gtk.Box(spacing=8)
        button.sd_title = full_text_when_cut(new_label(css_classes=("sd-activity-title",), hexpand=True))
        button.sd_when = new_label(css_classes=("sd-t3", "sd-small"), ellipsize=False)
        first_line.append(button.sd_title)
        first_line.append(button.sd_when)
        texts.append(first_line)

        # What to do about an error is a sentence, not a name that can be cut
        is_sentence = line["item"]["kind"] in {"disk", "backup", "data"}
        button.sd_detail = new_label(css_classes=("sd-t2", "sd-small"), wrap=is_sentence)

        if is_sentence:
            button.sd_detail.set_max_width_chars(40)
        else:
            full_text_when_cut(button.sd_detail)

        texts.append(button.sd_detail)
        row.append(texts)

        button.connect("clicked", self.on_item_clicked)
        return button

    def _update_item(self, button, line):

        button.sd_item_ids = line["ids"]
        button.sd_action = line["action"]
        self._set_dot(button, line["is_seen"])

        # A label that is told the same text again asks for another layout
        for label, text in ((button.sd_title, line["name"]), (button.sd_detail, line["detail"]),
                            (button.sd_when, self.get_when(line["item"]["time"]))):
            if label.get_text() != text:
                label.set_text(text)

    @staticmethod
    def get_when(timestamp):
        """"5 minutes ago", or its day."""
        return (as_line_start(format_time_ago(timestamp)) if get_days_ago(timestamp) == 0
                else format_day_heading(timestamp))

    @staticmethod
    def _set_dot(button, is_seen):

        button.sd_is_seen = is_seen
        (remove_css_class if is_seen else add_css_class)(button.sd_dot, "sd-unseen-dot")

    def _get_item_buttons(self):

        child = self.list_box.get_first_child()

        while child is not None:
            if hasattr(child, "sd_item_ids"):
                yield child

            child = child.get_next_sibling()

    def on_item_clicked(self, button):

        # What you open is read. The uploads denied, when their page shows them
        if not button.sd_is_seen:
            self.mark_seen(button.sd_item_ids)

        if button.sd_action is not None:
            self.popover.popdown()
            button.sd_action()

    # What each thing says, and where it takes you #

    @staticmethod
    def get_request(item):

        if item["kind"] != "request" or core.souldigger is None or core.souldigger.db is None:
            return None

        return core.souldigger.db.get_access_request(item["data"].get("request_id", -1))

    @staticmethod
    def get_request_title(item, request):
        """What they asked for."""

        return item["data"].get("title") or ", ".join(
            row["name"] or row["path"] for row in core.souldigger.db.get_access_request_items(request["id"]))

    def get_short_text(self, item):
        """(who or what, what happened): the two lines of a notice in the panel, without its time."""

        kind = item["kind"]
        data = item["data"]
        quoted = _("“%s”")
        request = self.get_request(item)

        if request is not None:
            text = _("Asks you for access to %s") if request["state"] == "pending" else _("Asked you for access to %s")
            return request["username"], text % (quoted % self.get_request_title(item, request))

        if kind == "locked_download":
            return data.get("user", ""), _("Downloaded %s · locked") % (quoted % data.get("folder", ""))

        if kind == "access_granted":
            return data.get("user", ""), _("Unlocked %s for you") % (quoted % data.get("folder", ""))

        if kind in {"wish", "wish_done"}:
            detail = _("Wish found") if kind == "wish" else _("Wish downloaded")

            if num_users := data.get("users", 0):
                who = ngettext("%s user has it", "%s users have it", num_users) % humanize(num_users)
                detail += f" · {who[:1].lower()}{who[1:]}"

            return data.get("label") or data.get("query", ""), detail

        if kind == "done":
            return data.get("title") or data.get("folder", ""), self.get_finished_text(data)

        if kind == "music":
            return data.get("artist", ""), _("New music: %s") % (quoted % data.get("title", ""))

        if kind == "check":
            text = _("Suspicious FLAC") if data.get("result") == "suspect" else _("Broken file")
            return data.get("file", ""), f"{text} · {data.get('folder', '')}"

        if kind == "pm":
            count = data.get("count", 1)

            if item.get("is_unread_chat"):
                num_messages = ngettext("%(num)s unread message", "%(num)s unread messages", count) % {
                    "num": humanize(count)}
                return data["user"], " · ".join(part for part in (num_messages, data["message"]) if part)

            return data.get("user", ""), ngettext(
                "%(num)s private message while you were away", "%(num)s private messages while you were away",
                count) % {"num": humanize(count)}

        if kind == "follow":
            return data.get("user", ""), _("Started following you")

        if kind == "version":
            return "Digsikah " + data.get("version", ""), _("New version")

        # An error: its title, and what to do about it
        if kind == "disk":
            title, text = core.activity.get_folder_error_text(data.get("path", ""), data.get("is_full"))

        elif kind == "backup":
            title, text = core.activity.get_backup_failed_text(data.get("path", ""))

        else:
            title, text = core.activity.get_data_recovered_text(data.get("backup_time"))

        # A line doesn't end in "D:" (word joiner)
        return title, text.replace(":\\", ":\u2060\\")

    @staticmethod
    def get_finished_text(data):

        num_songs = data.get("num_songs", 0)

        if data.get("is_album"):
            return _("Album finished")

        if num_songs == 1:
            return _("Song downloaded")

        if num_songs:
            return ngettext("%(num)s song downloaded", "%(num)s songs downloaded", num_songs) % {
                "num": humanize(num_songs)}

        # The lines of earlier versions don't say what arrived
        return _("Download finished")

    def get_action(self, item):  # pylint: disable=too-many-return-statements
        """Where a click on the notice takes you, or None for the ones that aren't shown."""

        kind = item["kind"]
        data = item["data"]
        window = self.window

        if kind == "request":
            return self.show_access_requests if self.get_request(item) is not None else None

        if kind == "locked_download":
            # Their rows selected, as the Windows notice about an upload does
            return partial(self.show_uploads_of, data.get("user", ""))

        if kind == "access_granted":
            return partial(self.download_unlocked, data.get("user", ""), data.get("path", ""))

        if kind == "wish":
            # Straight to the wish's results, which is where you download it from
            query = data.get("query", "")
            return partial(window.search.open_wish, query) if query else window.search.show_wishes

        if kind == "wish_done":
            return partial(self.show_download_folder, data.get("path", ""))

        if kind == "done":
            folder_path = data.get("path", "")

            if folder_path and not self._is_album_in_downloads(folder_path) and os.path.isdir(encode_path(folder_path)):
                # Cleared from the list, a click would open Downloads and say nothing. The songs are on the disk
                return partial(open_folder, folder_path)

            return partial(self.show_download_folder, folder_path)

        if kind == "music":
            return partial(core.search.do_search, get_search_text(f"{data.get('artist', '')} {data.get('title', '')}"),
                           SearchMode.GLOBAL)

        if kind == "check":
            return partial(self.show_download_file, data.get("user"), data.get("folder"), data.get("file"))

        if kind == "disk":
            return lambda: window.change_main_page(window.downloads_page)

        if kind == "backup":
            return lambda: window.application.on_preferences(page_id="tools")

        if kind == "data":
            return lambda: window.change_main_page(window.myshares.page)

        if kind == "pm":
            return partial(core.privatechat.show_user, data.get("user", ""))

        if kind == "follow":
            return partial(self.show_person, data.get("user", ""))

        if kind == "version":
            url = data.get("url", "")
            return lambda: open_uri(url) if url.startswith("https://github.com/") else None

        return self.show_denied if kind == "leech" else None

    def download_unlocked(self, username, virtual_path):
        """The downloads that didn't happen, again, in Downloads; if they were cleared, their folders."""

        if core.accessrequests is not None and core.accessrequests.retry_sent_request(username, virtual_path):
            self.window.change_main_page(self.window.downloads_page)
            return

        if username:
            self.window.userbrowse.sd_open_person(username, "folders")

    def show_person(self, username):

        if username and self.window.sd_users is not None:
            self.window.sd_users.show_user(username)

    def show_uploads_of(self, username):

        window = self.window
        window.change_main_page(window.uploads_page)

        if username:
            window.application.select_upload_rows(username)

    @staticmethod
    def _is_album_in_downloads(folder_path):
        return any(transfer.folder_path == folder_path for transfer in core.downloads.transfers.values())

    def show_download_folder(self, folder_path):
        """Downloads, with the album selected and in sight, as a notice about an upload does with that person's rows.
        If it was cleared from the list, just Downloads."""

        window = self.window
        window.change_main_page(window.downloads_page)

        if not folder_path:
            return

        tree_view = window.downloads.tree_view

        for iterator in list(tree_view.iterators.values()):
            if getattr(tree_view.get_row_value(iterator, "transfer_data"), "folder_path", None) == folder_path:
                tree_view.unselect_all_rows()
                tree_view.select_row(iterator)
                return

        # Not in the list with that folder: Clean up the names moved it to another one, or it was cleared
        for iterator in list(tree_view.iterators.values()):
            transfer = tree_view.get_row_value(iterator, "transfer_data")

            # The rows of a person and of an album have a status too, but no file
            if (hasattr(transfer, "virtual_path") and transfer.status == TransferStatus.FINISHED
                    and os.path.dirname(core.downloads.get_current_download_file_path(transfer)) == folder_path):
                tree_view.unselect_all_rows()
                tree_view.select_row(iterator)
                return

        if not os.path.isdir(encode_path(folder_path)):
            open_folder(folder_path)

    def show_download_file(self, username, folder_name, basename):
        """Downloads, with that file selected and in sight, if it's still in the list."""

        self.window.change_main_page(self.window.downloads_page)
        tree_view = self.window.downloads.tree_view

        for iterator in list(tree_view.iterators.values()):
            transfer = tree_view.get_row_value(iterator, "transfer_data")
            virtual_path = getattr(transfer, "virtual_path", None)

            if (virtual_path and transfer.username == username
                    and virtual_path.split("\\")[-2:] in ([folder_name, basename], [basename])):
                tree_view.unselect_all_rows()
                tree_view.select_row(iterator)
                return

    def show_access_requests(self):
        self.window.change_main_page(self.window.myshares.page)
        self.window.myshares.show_requests()
