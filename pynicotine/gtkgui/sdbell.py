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
from pynicotine.gtkgui.widgets.sdidle import idle_add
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
    return f"<b>{escape(str(text))}</b>"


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

# The rows made before the panel shows, more than fit in it. The rest come a few at a time, without holding it up
NUM_FIRST_ROWS = 20
NUM_NEXT_ROWS = 4

# The people a group shows when it opens: the last ones, so it doesn't bury the other notices. "Show 1 more" would
# take the room of that one
MAX_PEOPLE = 5
FOLLOWED_HEIGHT = 140  # px, two people and a piece of the next one, so it's clear that there are more
MARK_SEEN_DELAY = 400  # ms, a little more than a group takes to open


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
        self.fill_id = None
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
        """What was read loses its dot, and nothing else moves: a group you've just clicked is opening."""

        if core.activity is not None:
            seen_ids = {item["id"] for item in core.activity.get_items() if item["seen"]}
            has_unseen = False

            for button in self._get_item_buttons(self.list_box):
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

    def on_mark_all_read(self, *_args):
        core.activity.mark_all_seen()

    def populate(self):
        """The rows that are already there stay, with what changed in them: made again, a group that was opening
        closed and opened at once, and the list lost its place and the row under the pointer."""

        if self.fill_id is not None:
            GLib.source_remove(self.fill_id)
            self.fill_id = None

        items = core.activity.get_items() if core.activity is not None else []
        self.read_button.set_sensitive(any(not item["seen"] for item in items))
        self.read_button.set_visible(bool(items))

        rows = []
        current_day = None

        for day, group in self.group_items(items):
            if day != current_day:
                current_day = day
                rows.append((("day", day), self._create_day_label, None, day))

            # A group is known by its oldest notice: the new ones come before it
            oldest_id = group[-1][0]["id"]

            if len(group) > 1:
                rows.append((("group", oldest_id), self._create_group, self._update_group, group))
            else:
                rows.append((("item", oldest_id), self._create_item, self._update_item, group[0]))

        if not rows:
            rows.append((("empty",), self._create_empty, None, None))

        filling = self._fill(self.list_box, rows)

        def fill_some(num_rows):

            for _new_row in filling:
                num_rows -= 1

                if not num_rows:
                    return True

            return False

        def fill_next():

            if fill_some(NUM_NEXT_ROWS):
                self.fill_id = idle_add(fill_next)
            else:
                self.fill_id = None

        if fill_some(NUM_FIRST_ROWS):
            self.fill_id = idle_add(fill_next)

    @staticmethod
    def _fill(box, rows):
        """Leaves in the box the rows (key, create, update, data), in their order, and gives each one it has to
        make, so whoever fills it can stop there and go on later."""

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

    @staticmethod
    def _create_day_label(day):

        day_label = Gtk.Label(label=day, xalign=0, margin_start=12, margin_top=8, margin_bottom=4)
        # Small and grey, so the notices stand out, as the groups of Wishes
        add_css_class(day_label, "sd-caption")
        add_css_class(day_label, "sd-t2")
        return day_label

    def group_items(self, items):
        """Notification grouping, as in Windows 11 and Android. Uploads denied, the ones that pile up and matter least,
        are one line at the end of their day: a summary that unfolds. Returns [(day, [(item, text)])], a person only
        once in each group, with the text of get_item_text."""

        groups = []
        piled = {}
        current_day = None

        def end_day():
            if piled:
                groups.append((current_day, list(piled.values())))
                piled.clear()

        for item in items:
            text = self.get_item_text(item)

            if text is None:
                continue

            day = format_day_heading(item["time"])

            if day != current_day:
                end_day()
                current_day = day

            if item["kind"] not in self.GROUPED_KINDS:
                groups.append((day, [(item, text)]))
                continue

            user = item["data"].get("user")

            if user in piled:
                # The same person twice: one name, and its dot goes out with the line
                piled[user][0].setdefault("also_ids", []).append(item["id"])
            else:
                piled[user] = (item, text)

        end_day()
        return groups

    def _create_group(self, group):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.sd_group_id = key = group[-1][0]["id"]
        box.sd_button = button = self._create_item(group[0])

        chevron = Gtk.Image(icon_name="sd-chevron-down-symbolic")
        add_css_class(chevron, "sd-t2")
        add_css_class(chevron, "sd-expander-chevron")  # Turns over as it opens, like WinUI's Expander
        button.get_child().append(self._first_line_cell(chevron))
        box.append(button)

        # The people of a group hang from a thin line under its icon, so it's clear where it ends without a box
        box.sd_people = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.sd_more_people = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        more_revealer = Gtk.Revealer(child=box.sd_more_people, transition_duration=333,
                                     transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        box.sd_more_button = Gtk.Button(halign=Gtk.Align.START)
        add_css_class(box.sd_more_button, "flat")
        add_css_class(box.sd_more_button, "sd-activity-more")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(content, "sd-activity-people")

        # The button folds while they come out: gone at once, what is below would go up before going down
        box.sd_more_line = Gtk.Revealer(child=box.sd_more_button, transition_duration=167,
                                        transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)

        for child in (box.sd_people, more_revealer, box.sd_more_line):
            content.append(child)

        revealer = Gtk.Revealer(child=content, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        box.append(revealer)
        box.sd_is_whole = False

        def show_revealed():

            is_open = key in self.expanded_groups
            revealer.set_transition_duration(333 if is_open else 167)
            revealer.set_reveal_child(is_open)

            if is_open:
                chevron.add_css_class("sd-open")
            else:
                chevron.remove_css_class("sd-open")

            button.update_state([Gtk.AccessibleState.EXPANDED], [int(is_open)])

        def show_whole(is_whole):

            box.sd_is_whole = is_whole
            box.sd_more_line.set_reveal_child(not is_whole and box.sd_more_people.get_first_child() is not None)
            more_revealer.set_reveal_child(is_whole)

        def toggle():

            self.expanded_groups.symmetric_difference_update({key})
            is_open = key in self.expanded_groups

            if is_open:
                # It always opens with the last ones, out of sight until here
                show_whole(False)

            show_revealed()
            self._show_group_detail(box)

            if is_open:
                self._follow_opening(box, revealer)

        def on_more(*_args):

            show_whole(True)
            # Its button goes away: the keyboard goes on from the first of those that come out
            box.sd_more_people.get_first_child().grab_focus()

        box.sd_more_button.connect("clicked", on_more)
        show_revealed()
        button.sd_toggle = toggle
        return box

    def _update_group(self, box, group):

        first = group[0][0]
        num_users = len(group)
        markup = ngettext("%(num)s person who doesn't share", "%(num)s people who don't share", num_users) % {
            "num": _bold(humanize(num_users))}
        summary = {"id": first["id"], "kind": first["kind"], "seen": all(item["seen"] for item, _text in group),
                   "data": first["data"], "time": first["time"], "is_group": True,
                   "also_ids": [item_id for item, _text in group for item_id in (
                       item["id"], *item.get("also_ids", ()))]}
        self._update_item(box.sd_button, (summary, (markup, self._get_group_detail(box), None)))

        people = [(("item", item["id"]), self._create_person, self._update_item, (item, text)) for item, text in group]
        num_first = MAX_PEOPLE if num_users > MAX_PEOPLE + 1 else num_users
        num_more = num_users - num_first

        for people_box, rows in ((box.sd_people, people[:num_first]), (box.sd_more_people, people[num_first:])):
            for _new_row in self._fill(people_box, rows):
                pass

        box.sd_more_line.set_reveal_child(num_more > 0 and not box.sd_is_whole)
        box.sd_more_button.set_label(ngettext("Show %(num)s more", "Show %(num)s more", num_more) % {
            "num": humanize(num_more)})

    def _get_group_detail(self, box):

        # Without a time: it's at the end of the day whenever the last one came, and each person has theirs. Once open,
        # what they wanted is right below
        is_open = box.sd_group_id in self.expanded_groups
        return _("Uploads denied") if is_open else _("Uploads denied · see what they wanted")

    def _show_group_detail(self, box):

        detail = box.sd_button.sd_detail
        detail.sd_shown_text = text = tie_words(self._get_group_detail(box), last_letters=8)
        detail.set_text(text)

    def _follow_opening(self, box, revealer):
        """A group at the end of the list opens out of sight: the list goes up with it until the first people show, and
        no more, so the line you clicked doesn't go far from the pointer."""

        adjustment = self.scrolled.get_vadjustment()
        seen_height = round(FOLLOWED_HEIGHT * get_ui_scale())

        def on_frame(*_args):

            _success, bounds = box.compute_bounds(self.list_box)
            top = bounds.get_y()
            bottom = top + box.sd_button.get_height() + min(revealer.get_height(), seen_height)
            value = min(top, bottom - adjustment.get_page_size())

            if value > adjustment.get_value():
                adjustment.set_value(value)

            if not revealer.get_mapped() or not revealer.get_reveal_child():
                return GLib.SOURCE_REMOVE

            if not revealer.get_child_revealed():
                return GLib.SOURCE_CONTINUE

            # Here the sizes are still those of the frame before: a couple more to get to the end
            nonlocal num_last_frames
            num_last_frames -= 1
            return GLib.SOURCE_CONTINUE if num_last_frames else GLib.SOURCE_REMOVE

        num_last_frames = 2
        box.add_tick_callback(on_frame)

    def _create_person(self, data):
        return self._create_item(data, is_person=True)

    def _create_item(self, data, is_person=False):
        """The row of a notice, without its texts (_update_item)."""

        item, _text = data

        # Fixed columns: icon | texts | chevron. The icon starts where "Activity" and the days do, and the unread dot
        # sits on its corner, as on the bell of the top bar (WinUI's InfoBadge): with a column of its own, every read
        # notice was left with an empty space before its icon. Icon and chevron are level with the title's first line.
        # The people of a group have neither dot nor icon (the line above has them)
        row = Gtk.Box(spacing=16)
        button = Gtk.Button(child=row)
        add_css_class(button, "flat")
        add_css_class(button, "sd-activity-item")

        icon = first_line_icon(self.ICONS.get(item["kind"], "sd-info-symbolic"))
        add_css_class(icon, "sd-t2")
        button.sd_dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.START)
        button.sd_is_person = is_person
        button.sd_toggle = None

        if not is_person:
            lead = Gtk.Overlay(child=icon, valign=Gtk.Align.START)
            lead.add_overlay(button.sd_dot)
            row.append(lead)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2 if is_person else 4, hexpand=True)
        button.sd_title = Gtk.Label(xalign=0, use_markup=True)
        add_css_class(button.sd_title, "sd-activity-title")

        if is_person:
            # The name and, at the end of its line, when
            button.sd_title.set_ellipsize(Pango.EllipsizeMode.END)
            button.sd_title.set_hexpand(True)
            button.sd_time = Gtk.Label(xalign=1)
            add_css_class(button.sd_time, "sd-t3")
            add_css_class(button.sd_time, "sd-small")
            title_line = Gtk.Box(spacing=8)
            title_line.append(button.sd_title)
            title_line.append(button.sd_time)
            texts.append(title_line)
            button.set_tooltip_text(_("Open their profile"))
        else:
            button.sd_title.set_wrap(True)
            button.sd_title.set_max_width_chars(40)
            texts.append(button.sd_title)

        button.sd_songs = ()
        button.sd_songs_label = None
        button.sd_detail = Gtk.Label(xalign=0, wrap=True, max_width_chars=40)
        add_css_class(button.sd_detail, "sd-t2" if is_person else "sd-t3")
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

        if button.sd_is_person:
            # The title of the group already says what happened to them
            num_files = item["data"].get("files", 0)
            markup = escape(item["data"].get("user", ""))
            detail = as_line_start(ngettext("shares %(num)s file", "shares %(num)s files", num_files) % {
                "num": humanize(num_files)})
            button.sd_time.set_text(as_line_start(format_time_ago(item["time"])))

        # A label that is told the same text again asks for another layout
        for label, set_text, text in (
            (button.sd_title, button.sd_title.set_markup, tie_words(markup)),
            # "and 19 more" stays together
            (button.sd_detail, button.sd_detail.set_text, tie_words(detail, last_letters=8))
        ):
            if getattr(label, "sd_shown_text", None) != text:
                label.sd_shown_text = text
                set_text(text)

        # Not on the summary line of a group, which is about people
        songs = [] if item["kind"] != "leech" or item.get("is_group") else get_refused_songs(
            item["data"].get("user", ""), item["time"])

        if songs != list(button.sd_songs):
            texts = button.sd_detail.get_parent()

            if button.sd_songs_label is not None:
                texts.remove(button.sd_songs_label)

            button.sd_songs = songs
            button.sd_songs_label = (
                self._create_person_songs(songs) if button.sd_is_person else self._create_songs_label(songs))

            if button.sd_songs_label is not None:
                texts.insert_child_after(button.sd_songs_label, texts.get_first_child())

            # What a person wanted says more than how much they share
            button.sd_detail.set_visible(not songs or not button.sd_is_person)

    @staticmethod
    def _set_dot(button, is_seen):

        button.sd_is_seen = is_seen
        is_shown = not is_seen and not button.sd_is_person
        (add_css_class if is_shown else remove_css_class)(button.sd_dot, "sd-unseen-dot")
        (remove_css_class if is_shown else add_css_class)(button.sd_dot, "sd-seen-dot")

    @classmethod
    def _get_item_buttons(cls, box):

        child = box.get_first_child()

        while child is not None:
            if hasattr(child, "sd_people"):
                yield child.sd_button
                yield from cls._get_item_buttons(child.sd_people)
                yield from cls._get_item_buttons(child.sd_more_people)

            elif hasattr(child, "sd_item_ids"):
                yield child

            child = child.get_next_sibling()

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

    def _create_songs_label(self, songs):
        """"Wanted: Teardrop, Angel and 3 more" under a notice of uploads denied; on hover, what can't be read there."""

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

        label.set_tooltip_text(self._get_songs_tooltip(songs))
        return label

    def _create_person_songs(self, songs):
        """"Teardrop and 3 more" under a person of a group: the first is cut, how many more there are is not."""

        if not songs:
            return None

        line = Gtk.Box(spacing=4)
        first = Gtk.Label(label=songs[0], xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(first, "sd-t2")
        add_css_class(first, "sd-small")
        line.append(first)

        if len(songs) == 1:
            full_text_when_cut(first)
            return line

        more = Gtk.Label(label=_("and %s more") % humanize(len(songs) - 1), xalign=0)
        add_css_class(more, "sd-t3")
        add_css_class(more, "sd-small")
        line.append(more)
        line.set_tooltip_text(self._get_songs_tooltip(songs))
        return line

    def _get_songs_tooltip(self, songs):

        tooltip = "\n".join(songs[:self.MAX_SONGS_TOOLTIP])

        if len(songs) > self.MAX_SONGS_TOOLTIP:
            tooltip += "\n" + _("and %s more") % humanize(len(songs) - self.MAX_SONGS_TOOLTIP)

        return tooltip

    def on_item_clicked(self, button):

        if button.sd_is_person and not button.get_ancestor(Gtk.Revealer).get_child_revealed():
            # The second click of a double click on the group, with the people already under the pointer
            return

        is_seen = button.sd_is_seen
        self._set_dot(button, True)

        if button.sd_toggle is not None:
            # A group only unfolds. Writing on the disk can take longer than a frame, so it waits until it's open
            button.sd_toggle()

            if not is_seen:
                GLib.timeout_add(MARK_SEEN_DELAY, self._mark_seen, button.sd_item_ids)

            return

        # What you open is read
        if not is_seen:
            self._mark_seen(button.sd_item_ids)

        if button.sd_action is not None:
            self.popover.popdown()
            button.sd_action()

    @staticmethod
    def _mark_seen(item_ids):

        if core.activity is not None:
            core.activity.mark_seen(item_ids)

        return GLib.SOURCE_REMOVE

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
