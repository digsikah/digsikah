# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bell: a short panel with what matters most. All of it, with more detail, is on its page (sdactivitypage.py)."""

import os
import time

from html import escape

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.widgets.sdnote import open_folder
from pynicotine.sdactivity import is_do_not_disturb
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_words
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.gtkgui.sdlayout import animated_icon
from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.sdlayout import first_line_icon
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_day_heading
from pynicotine.sddates import format_time_ago
from pynicotine.sdmissing import get_search_text
from pynicotine.sdsongs import get_song_title
from pynicotine.search import SearchMode
from pynicotine.utils import humanize
from pynicotine.transfers import TransferStatus
from pynicotine.utils import encode_path


def _bold(text):
    return f"<span weight='600'>{escape(str(text))}</span>"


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

# What the panel shows before "Show all activity": it's a glance, not the list
MAX_NOTICES = 4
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
        self.read_button = Gtk.Button(label=_("Mark all as read"), valign=Gtk.Align.CENTER)
        with_icon(self.read_button, "sd-checkmark-symbolic")
        add_css_class(self.read_button, "flat")
        add_css_class(self.read_button, "sd-link")
        self.read_button.connect("clicked", self.on_mark_all_read)
        header.append(title)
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
        box.append(Gtk.Separator())

        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=4, margin_end=4,
                                margin_top=4, margin_bottom=8)
        self.scrolled = Gtk.ScrolledWindow(child=self.list_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           propagate_natural_height=True,
                                           max_content_height=round(520 * get_ui_scale()))
        box.append(self.scrolled)

        self.more_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.more_box.append(Gtk.Separator())
        more_button = Gtk.Button(label=_("Show all activity"), halign=Gtk.Align.CENTER, margin_top=4, margin_bottom=4)
        add_css_class(more_button, "flat")
        add_css_class(more_button, "sd-activity-all")
        more_button.connect("clicked", self.on_show_all)
        self.more_box.append(more_button)
        box.append(self.more_box)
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

    def on_activity_seen(self, *_args):
        """What was read loses its dot, and nothing else moves."""

        if core.activity is not None:
            seen_ids = {item["id"] for item in core.activity.get_items() if item["seen"]}
            has_unseen = False

            for button in self._get_item_buttons():
                is_seen = seen_ids.issuperset(button.sd_item_ids)
                has_unseen = has_unseen or not is_seen
                self._set_dot(button, is_seen)

            self.read_button.set_sensitive(has_unseen)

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

        items = core.activity.get_items() if core.activity is not None else []
        self.read_button.set_sensitive(any(not item["seen"] for item in items))
        self.read_button.set_visible(bool(items))

        rows = [(key, self._create_item, self._update_item, data) for key, data in self.get_summary(items)]
        self.more_box.set_visible(bool(rows))

        if not rows:
            rows.append((("empty",), self._create_empty, None, None))

        for _new_row in keep_or_create(self.list_box, rows):
            pass

    def get_summary(self, items):
        """The lines of the panel: first the requests that wait for your answer, then the last things that came, with
        the albums of an artist in one line, and at the end the uploads denied of the last day, the ones that pile up
        and matter least. Returns [(key, (item, (markup, detail, action)))]."""

        groups = {}
        denied = [item for item in items if item["kind"] == "leech"]

        for item in items:
            if item["kind"] == "leech":
                continue

            text = self.get_item_text(item)

            if text is None:
                continue

            artist = self._get_album_artist(item)
            key = ("albums", artist, format_day_heading(item["time"])) if artist else ("item", item["id"])
            groups.setdefault(key, []).append((item, text))

        waiting = [key for key, group in groups.items() if self.is_waiting(group[0][0])]
        keys = waiting + [key for key in groups if key not in waiting]
        lines = [self._sum_up(groups[key], key) for key in keys[:MAX_NOTICES]]

        if denied and time.time() - denied[0]["time"] < 24 * 60 * 60:
            lines.append((("denied",), self._sum_up_denied(denied)))

        return lines

    @staticmethod
    def is_waiting(item):
        """A request that you haven't answered."""

        if item["kind"] != "request" or core.souldigger is None or core.souldigger.db is None:
            return False

        request = core.souldigger.db.get_access_request(item["data"].get("request_id", -1))
        return request is not None and request["state"] == "pending"

    @staticmethod
    def _get_album_artist(item):

        if item["kind"] != "done" or not item["data"].get("is_album"):
            return None

        artist, separator, _album = item["data"].get("title", "").partition(ALBUM_SEPARATOR)
        return artist if separator else None

    def _sum_up(self, group, key):

        first, text = group[0]

        if len(group) == 1:
            return ("item", first["id"]), (first, text)

        artist = key[1]
        names = [item["data"]["title"].partition(ALBUM_SEPARATOR)[2] for item, _text in group]
        markup = ngettext("%(artist)s: %(num)s album finished", "%(artist)s: %(num)s albums finished", len(group)) % {
            "artist": _bold(artist), "num": humanize(len(group))}
        summary = {**first, "seen": all(item["seen"] for item, _text in group),
                   "also_ids": [item["id"] for item, _text in group]}
        return key, (summary, (
            markup, f"{as_line_start(format_time_ago(first['time']))} · {', '.join(names)}", self.show_page))

    def _sum_up_denied(self, denied):

        last_day = format_day_heading(denied[0]["time"])
        denied = [item for item in denied if format_day_heading(item["time"]) == last_day]
        num_users = len({item["data"].get("user") for item in denied})
        people = ngettext("%(num)s person who doesn't share", "%(num)s people who don't share", num_users) % {
            "num": humanize(num_users)}
        summary = {**denied[0], "seen": all(item["seen"] for item in denied),
                   "also_ids": [item["id"] for item in denied]}
        return summary, (_("Uploads denied"), f"{last_day} · {people}", self.show_denied)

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

    def _create_item(self, data):
        """The row of a notice, without its texts (_update_item)."""

        item, _text = data

        # Fixed columns: icon | texts. The icon starts where "Activity" does, and the unread dot sits on its corner, as
        # on the bell of the top bar (WinUI's InfoBadge): with a column of its own, every read notice was left with an
        # empty space before its icon. The icon is level with the title's first line
        row = Gtk.Box(spacing=16)
        button = Gtk.Button(child=row)
        add_css_class(button, "flat")
        add_css_class(button, "sd-activity-item")

        icon = first_line_icon(self.ICONS.get(item["kind"], "sd-info-symbolic"))
        add_css_class(icon, "sd-t2")
        button.sd_dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.START)
        lead = Gtk.Overlay(child=icon, valign=Gtk.Align.START)
        lead.add_overlay(button.sd_dot)
        row.append(lead)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        button.sd_title = Gtk.Label(xalign=0, use_markup=True, wrap=True, max_width_chars=40)
        add_css_class(button.sd_title, "sd-activity-title")
        texts.append(button.sd_title)

        # One line: the names of many albums are cut, and whole under the pointer
        button.sd_detail = full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(button.sd_detail, "sd-t3")
        add_css_class(button.sd_detail, "sd-small")
        texts.append(button.sd_detail)
        row.append(texts)

        button.connect("clicked", self.on_item_clicked)
        return button

    def _update_item(self, button, data):

        item, (markup, detail, action) = data
        button.sd_item_ids = {item["id"], *item.get("also_ids", ())}
        button.sd_action = action
        self._set_dot(button, item["seen"])

        # A label that is told the same text again asks for another layout
        for label, set_text, text in (
            (button.sd_title, button.sd_title.set_markup, tie_words(markup)),
            (button.sd_detail, button.sd_detail.set_text, detail)
        ):
            if getattr(label, "sd_shown_text", None) != text:
                label.sd_shown_text = text
                set_text(text)

    @staticmethod
    def _set_dot(button, is_seen):

        button.sd_is_seen = is_seen
        (remove_css_class if is_seen else add_css_class)(button.sd_dot, "sd-unseen-dot")
        (add_css_class if is_seen else remove_css_class)(button.sd_dot, "sd-seen-dot")

    def _get_item_buttons(self):

        child = self.list_box.get_first_child()

        while child is not None:
            if hasattr(child, "sd_item_ids"):
                yield child

            child = child.get_next_sibling()

    def on_item_clicked(self, button):

        # What you open is read. The uploads denied, when their page shows them
        if not button.sd_is_seen and core.activity is not None:
            core.activity.mark_seen(button.sd_item_ids)

        if button.sd_action is not None:
            self.popover.popdown()
            button.sd_action()

    # What each thing says, and where it takes you #

    def get_item_text(self, item):  # pylint: disable=too-many-return-statements
        """(markup, detail, action), or None for things we don't show."""

        kind = item["kind"]
        data = item["data"]
        when = as_line_start(format_time_ago(item["time"]))
        window = self.window

        def bold(text):
            return f"<span weight='600'>{escape(str(text))}</span>"

        def quoted(text):
            return escape(_("“%s”") % text)

        if kind == "request":
            database = core.souldigger.db if core.souldigger is not None else None
            request = database.get_access_request(data.get("request_id", -1)) if database is not None else None

            if request is None:
                return None

            names = [data["title"]] if data.get("title") else [
                row["name"] or row["path"] for row in database.get_access_request_items(request["id"])]
            return (
                _("%(user)s asks you for access to %(item)s") % {
                    "user": bold(request["username"]), "item": quoted(", ".join(names))},
                _("%s · open Access requests") % when,
                self.show_access_requests
            )

        if kind == "locked_download":
            return (
                _("%(user)s downloaded %(folder)s · locked") % {
                    "user": bold(data.get("user", "")), "folder": quoted(data.get("folder", ""))},
                _("%s · open Uploads") % when,
                # Their rows selected, as the Windows notice about an upload does
                lambda username=data.get("user", ""): self.show_uploads_of(username)
            )

        if kind == "access_granted":
            # A request you sent, accepted
            return (
                _("%(user)s unlocked %(folder)s for you") % {
                    "user": bold(data.get("user", "")), "folder": quoted(data.get("folder", ""))},
                _("%s · download it now") % when,
                lambda username=data.get("user", ""), path=data.get("path", ""): self.download_unlocked(username, path)
            )

        if kind == "wish":
            num_users = data.get("users", 0)
            wish = bold(data.get("label") or data.get("query", ""))
            detail = _("%s · see the results") % when

            if num_users:
                who = ngettext("%s user has it", "%s users have it", num_users) % humanize(num_users)
                detail = f"{when} · {who[:1].lower()}{who[1:]}"

            # Straight to the wish's results, which is where you download it from
            return (_("Wish found: %s") % wish, detail,
                    lambda query=data.get("query", ""): window.search.open_wish(query) if query
                    else window.search.show_wishes())

        if kind == "wish_done":
            return (
                _("Wish downloaded: %s") % bold(data.get("label") or data.get("query", "")),
                _("%s · open Downloads") % when,
                lambda path=data.get("path", ""): self.show_download_folder(path)
            )

        if kind == "done":
            folder_path = data.get("path", "")
            num_songs = data.get("num_songs", 0)
            title = bold(data.get("title") or data.get("folder", ""))

            if data.get("is_album"):
                text = _("Album finished: %s") % title

            elif num_songs == 1:
                text = _("Song downloaded: %s") % title

            elif num_songs:
                text = _("%(num)s songs downloaded from: %(folder)s") % {
                    "num": humanize(num_songs), "folder": title}

            else:
                # The lines of earlier versions don't say what arrived
                text = _("Download finished: %s") % title

            if folder_path and not self._is_album_in_downloads(folder_path) and os.path.isdir(encode_path(folder_path)):
                # Cleared from the list, a click would open Downloads and say nothing. The songs are on the disk: the
                # line says so and opens their folder
                return (
                    text,
                    _("%s · open the folder") % when,
                    lambda path=folder_path: open_folder(path)
                )

            return (
                text,
                _("%s · open Downloads") % when,
                lambda path=folder_path: self.show_download_folder(path)
            )

        if kind == "music":
            artist, title = data.get("artist", ""), data.get("title", "")
            return (
                _("New music by %(artist)s: %(title)s") % {"artist": bold(artist), "title": quoted(title)},
                _("%s · search for it") % when,
                lambda: core.search.do_search(get_search_text(f"{artist} {title}"), SearchMode.GLOBAL)
            )

        if kind == "check":
            text = _("Suspicious FLAC: %(file)s in %(folder)s") if data.get("result") == "suspect" \
                else _("Broken file: %(file)s in %(folder)s")
            return (
                text % {"file": bold(data.get("file", "")), "folder": escape(data.get("folder", ""))},
                _("%s · open Downloads") % when,
                lambda: self.show_download_file(data.get("user"), data.get("folder"), data.get("file"))
            )

        if kind == "disk":
            title, text = core.activity.get_folder_error_text(data.get("path", ""), data.get("is_full"))
            return (
                # A line doesn't end in "D:" (word joiner)
                bold(title) + "\n" + escape(text.replace(":\\", ":\u2060\\")),
                _("%s · open Downloads") % when,
                lambda: window.change_main_page(window.downloads_page)
            )

        if kind == "backup":
            title, text = core.activity.get_backup_failed_text(data.get("path", ""))
            return (
                bold(title) + "\n" + escape(text.replace(":\\", ":\u2060\\")),
                _("%s · open Settings") % when,
                lambda: window.application.on_preferences(page_id="tools")
            )

        if kind == "data":
            title, text = core.activity.get_data_recovered_text(data.get("backup_time"))
            return (
                bold(title) + "\n" + escape(text),
                _("%s · open Shared Folders") % when,
                lambda: window.change_main_page(window.myshares.page)
            )

        if kind == "pm":
            count = data.get("count", 1)
            username = data.get("user", "")
            return (
                ngettext("%(user)s · %(num)s private message while you were away",
                         "%(user)s · %(num)s private messages while you were away", count) % {
                    "user": bold(username), "num": humanize(count)},
                _("%s · open the conversation") % when,
                lambda: core.privatechat.show_user(username)
            )

        if kind == "version":
            from pynicotine.utils import open_uri
            url = data.get("url", "")
            return (
                _("New version: %s") % bold("Digsikah " + data.get("version", "")),
                _("%s · open the download page") % when,
                lambda: open_uri(url) if url.startswith("https://github.com/") else None
            )

        if kind == "leech":
            return (
                ngettext("%(user)s shares %(num)s file: uploads denied",
                         "%(user)s shares %(num)s files: uploads denied",
                         data.get("files", 0)) % {
                    "user": bold(data.get("user", "")), "num": humanize(data.get("files", 0))},
                # A denied upload isn't in Uploads: their profile, where you can let them through or ban them.
                # "Card" (fitxa) is the pane beside a private chat, not this
                _("%s · open their profile") % when,
                lambda: self.show_person(data.get("user", ""))
            )

        return None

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
