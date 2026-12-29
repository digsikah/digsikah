# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bell: the activity center."""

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
from pynicotine.search import SearchMode
from pynicotine.utils import humanize
from pynicotine.transfers import TransferStatus
from pynicotine.utils import encode_path


def _bold(text):
    return f"<b>{escape(str(text))}</b>"


def _song_name(virtual_path):
    """"Artist\\Album\\01 Teardrop.flac" → "01 Teardrop": what you'd recognise, without the folders."""

    name = virtual_path.replace("/", "\\").rpartition("\\")[2]
    stem, dot, _extension = name.rpartition(".")
    return stem if dot and stem else name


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
        song = _song_name(virtual_path)

        if song not in songs:
            songs.append(song)

    return songs


# How long the bell swings (the CSS animation sd-bell-ring lasts the same)
RING_MS = 600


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
    GROUPED_KINDS = {"leech"}

    def __init__(self, window):

        self.window = window
        self.update_timer_id = None
        self.expanded_groups = set()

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

        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=4, margin_end=4, margin_top=4)
        self.scrolled = Gtk.ScrolledWindow(child=self.list_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           propagate_natural_height=True,
                                           max_content_height=round(520 * get_ui_scale()))
        box.append(self.scrolled)
        self.popover.set_child(box)

        for event_name, callback in (
            ("access-request-added", self.on_activity_changed),
            ("souldigger-activity-added", self.on_activity_changed),
            ("souldigger-activity-seen", self.on_activity_changed),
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

    def update(self):

        self.update_timer_id = None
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

        if is_open:
            self.populate()

        return False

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

    def on_popover_visible(self, *_args):

        if self.popover.get_visible():
            self.update()

    def on_mark_all_read(self, *_args):
        core.activity.mark_all_seen()

    def populate(self):

        while (child := self.list_box.get_first_child()) is not None:
            self.list_box.remove(child)

        items = core.activity.get_items() if core.activity is not None else []
        self.read_button.set_sensitive(any(not item["seen"] for item in items))
        self.read_button.set_visible(bool(items))

        if not items:
            # From the left and only as tall as its text, as Wishes without wishes. Without an icon: the button that
            # opens it, right above, already is the bell
            empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=12, margin_end=12,
                            margin_top=12, margin_bottom=8)
            empty.append(new_label(_("Nothing new"), css_classes=("sd-body-strong",)))
            empty_text = new_label(_("Here you'll see requests, found wishes, finished albums and messages "
                                     "from while you were away, for 30 days."), css_classes=("sd-t2",), wrap=True)
            empty_text.set_max_width_chars(30)
            empty.append(empty_text)
            self.list_box.append(empty)
            return

        current_day = None

        for day, group in self.group_items(items):
            if day != current_day:
                current_day = day
                day_label = Gtk.Label(label=day, xalign=0, margin_start=12, margin_top=8, margin_bottom=4)
                # Small and grey, so the notices stand out, as the groups of Wishes
                add_css_class(day_label, "sd-caption")
                add_css_class(day_label, "sd-t2")
                self.list_box.append(day_label)

            if len(group) > 1:
                self.list_box.append(self._create_group(group))
                continue

            item = group[0]
            self.list_box.append(self._create_item(item, *self.get_item_text(item)))

    def group_items(self, items):
        """Notification grouping, as in Windows 11 and Android: the same kind of notice, one after another on the
        same day, is one line with a summary that unfolds. Only uploads denied, the one that piles up: once a day
        for each person, but many people. Returns [(day, [items])], a person only once in each group."""

        groups = []

        for item in items:
            if self.get_item_text(item) is None:
                continue

            day = format_day_heading(item["time"])
            last = groups[-1] if groups else None

            if (item["kind"] in self.GROUPED_KINDS and last is not None and last[0] == day
                    and last[1][0]["kind"] == item["kind"]):
                users = {other["data"].get("user") for other in last[1]}

                if item["data"].get("user") in users:
                    # The same person twice: one name, and its dot goes out with the line
                    last[1][0].setdefault("also_ids", []).append(item["id"])
                else:
                    last[1].append(item)
                continue

            groups.append((day, [item]))

        return groups

    def _create_group(self, group):

        first = group[0]
        num_users = len(group)
        item_ids = [item["id"] for item in group]

        for item in group:
            item_ids.extend(item.get("also_ids", ()))

        markup = ngettext("%(num)s person who doesn't share: uploads denied",
                          "%(num)s people who don't share: uploads denied", num_users) % {
            "num": _bold(humanize(num_users))}
        names = ", ".join(item["data"].get("user", "") for item in group[:3])

        if num_users > 3:
            names = _("%(names)s and %(num)s more") % {"names": names, "num": humanize(num_users - 3)}

        detail = "%s · %s" % (as_line_start(format_time_ago(first["time"])), names)
        summary = {"id": first["id"], "kind": first["kind"], "seen": all(item["seen"] for item in group),
                   "data": first["data"], "time": first["time"], "is_group": True}

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        button = self._create_item(summary, markup, detail, None, item_ids=item_ids)

        chevron = Gtk.Image(icon_name="sd-chevron-down-symbolic")
        add_css_class(chevron, "sd-t2")
        add_css_class(chevron, "sd-expander-chevron")  # Turns over as it opens, like WinUI's Expander
        button.get_child().append(self._first_line_cell(chevron))
        button.set_tooltip_text(_("Show who"))
        box.append(button)

        # The people of a group keep the same columns: no dot and no icon (the line above has them), so their
        # names start where the title of the group starts
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        revealer = Gtk.Revealer(child=inner, reveal_child=False)
        box.append(revealer)

        for item in group:
            inner.append(self._create_item(item, *self.get_item_text(item), show_dot=False, show_icon=False))

        def show_revealed(revealed):
            revealer.set_transition_duration(333 if revealed else 167)
            revealer.set_reveal_child(revealed)

            if revealed:
                chevron.add_css_class("sd-open")
            else:
                chevron.remove_css_class("sd-open")

            button.set_tooltip_text(_("Hide") if revealed else _("Show who"))

        def on_toggle(*_args):
            # Kept across the rebuild that marking it as read brings
            if first["id"] in self.expanded_groups:
                self.expanded_groups.discard(first["id"])
            else:
                self.expanded_groups.add(first["id"])

            show_revealed(first["id"] in self.expanded_groups)

        show_revealed(first["id"] in self.expanded_groups)
        button.connect("clicked", on_toggle)
        return box

    def _create_item(self, item, markup, detail, action, item_ids=None, show_dot=True, show_icon=True):

        # Fixed columns: icon | texts | chevron. The icon starts where "Activity" and the days do, and the unread dot
        # sits on its corner, as on the bell of the top bar (WinUI's InfoBadge): with a column of its own, every read
        # notice was left with an empty space before its icon. Icon and chevron are level with the title's first line
        row = Gtk.Box(spacing=16)

        icon = first_line_icon(self.ICONS.get(item["kind"], "sd-info-symbolic"))
        add_css_class(icon, "sd-t2")
        unseen = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.START)
        add_css_class(unseen, "sd-unseen-dot" if not item["seen"] and show_dot else "sd-seen-dot")
        lead = Gtk.Overlay(child=icon, valign=Gtk.Align.START, opacity=int(show_icon))
        lead.add_overlay(unseen)
        row.append(lead)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        label = Gtk.Label(xalign=0, wrap=True, max_width_chars=40, use_markup=True)
        add_css_class(label, "sd-activity-title")
        label.set_markup(tie_words(markup))
        texts.append(label)

        songs_label = self._create_songs_label(item)

        if songs_label is not None:
            texts.append(songs_label)

        # "and 19 more" stays together
        detail_label = Gtk.Label(label=tie_words(detail, last_letters=8), xalign=0, wrap=True, max_width_chars=40)
        add_css_class(detail_label, "sd-t3")
        add_css_class(detail_label, "sd-small")
        texts.append(detail_label)
        row.append(texts)

        button = Gtk.Button(child=row)
        add_css_class(button, "flat")
        add_css_class(button, "sd-activity-item")
        button.connect("clicked", self.on_item_clicked, action, item_ids or [item["id"]], unseen)
        return button

    @staticmethod
    def _first_line_cell(widget):
        """The widget centred on the height of the title's first line (.sd-activity-cell, 16 px)."""

        widget.set_halign(Gtk.Align.CENTER)
        widget.set_valign(Gtk.Align.CENTER)
        cell = Gtk.Box(valign=Gtk.Align.START)
        add_css_class(cell, "sd-activity-cell")
        cell.append(widget)
        return cell

    MAX_SONGS_SHOWN = 2
    MAX_SONGS_TOOLTIP = 20

    def _create_songs_label(self, item):
        """"Wanted: Teardrop, Angel and 3 more" under a notice of uploads denied; on hover, what can't be read there.
        Not on the summary line of a group, which is about people."""

        if item["kind"] != "leech" or item.get("is_group"):
            return None

        songs = get_refused_songs(item["data"].get("user", ""), item["time"])

        if not songs:
            return None

        names = ", ".join(songs[:self.MAX_SONGS_SHOWN])

        if len(songs) > self.MAX_SONGS_SHOWN:
            names = _("%(names)s and %(num)s more") % {
                "names": names, "num": humanize(len(songs) - self.MAX_SONGS_SHOWN)}

        label = Gtk.Label(label=_("Wanted: %s") % names, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                          max_width_chars=40)
        add_css_class(label, "sd-t2")
        add_css_class(label, "sd-small")

        if len(songs) <= self.MAX_SONGS_SHOWN:
            return full_text_when_cut(label)

        tooltip = "\n".join(songs[:self.MAX_SONGS_TOOLTIP])

        if len(songs) > self.MAX_SONGS_TOOLTIP:
            tooltip += "\n" + _("and %s more") % humanize(len(songs) - self.MAX_SONGS_TOOLTIP)

        label.set_tooltip_text(tooltip)
        return label

    def on_item_clicked(self, _button, action, item_ids, unseen_dot):

        # What you open is read
        if core.activity is not None:
            unseen_dot.remove_css_class("sd-unseen-dot")
            add_css_class(unseen_dot, "sd-seen-dot")
            core.activity.mark_seen(item_ids)

        if action is None:
            # A group: it only unfolds
            return

        self.popover.popdown()
        action()

    # What each thing says, and where it takes you #

    def get_item_text(self, item):  # pylint: disable=too-many-return-statements
        """(markup, detail, action), or None for things we don't show."""

        kind = item["kind"]
        data = item["data"]
        when = as_line_start(format_time_ago(item["time"]))
        window = self.window

        def bold(text):
            return f"<b>{escape(str(text))}</b>"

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
            text = _("Wish found: %s") % wish

            if num_users:
                text = ngettext("Wish found: %(wish)s, %(num)s user has it",
                                "Wish found: %(wish)s, %(num)s users have it", num_users) % {
                    "wish": wish, "num": humanize(num_users)}

            # Straight to the wish's results, which is where you download it from
            return (text, _("%s · see the results") % when,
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
                text % {"file": escape(data.get("file", "")), "folder": bold(data.get("folder", ""))},
                _("%s · open Downloads") % when,
                lambda: window.change_main_page(window.downloads_page)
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

    def show_access_requests(self):
        self.window.change_main_page(self.window.myshares.page)
        self.window.myshares.show_requests()
