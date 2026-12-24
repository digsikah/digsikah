# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Browse's lists: the people you browsed lately and your saved lists. One click opens their folders. They're two
views of Users › People, next to the people you follow."""

import time

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label

MAX_RECENT = 8


def get_recent():
    """[[username, timestamp], …], newest first."""

    recent = config.sections["userbrowse"].get("sd_recent")
    return [item for item in recent if isinstance(item, list) and len(item) == 2] if isinstance(recent, list) else []


def remember_browsed(username):
    """Called each time someone's list opens. Your own list doesn't count."""

    own_username = core.users.login_username or config.sections["server"]["login"]

    if not username or username == own_username:
        return

    recent = [item for item in get_recent() if item[0] != username]
    recent.insert(0, [username, int(time.time())])
    config.sections["userbrowse"]["sd_recent"] = recent[:MAX_RECENT]


def forget_browsed(username=None):

    if username is None:
        config.sections["userbrowse"]["sd_recent"] = []
        return

    config.sections["userbrowse"]["sd_recent"] = [item for item in get_recent() if item[0] != username]


class BrowseHome:

    def __init__(self, window):

        self.window = window
        self.watched = set()
        self.person_menu = None

        # Browse is part of Users. Its list of people browsed lately is a view of Your people, next to the people you
        # follow; saved lists open from its ··· menu
        self.recent_card, self.recent_list, recent_title_row = self._card(_("Browsed lately"))
        clear_button = Gtk.Button(label=_("Clear"), valign=Gtk.Align.CENTER,
                                  tooltip_text=_("Forget the people you browsed lately"))
        add_css_class(clear_button, "flat")
        add_css_class(clear_button, "sd-link")
        clear_button.connect("clicked", self.on_clear_recent)
        recent_title_row.append(clear_button)
        self.clear_button = clear_button

    @staticmethod
    def _card(title):

        # The three as tall as the tallest, so the row looks even
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(card, "sd-browse-home-card")

        title_row = Gtk.Box(spacing=8)
        title_row.append(new_label(title, css_classes=("sd-box-title",), hexpand=True))
        card.append(title_row)

        list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(list_box, "sd-browse-home-list")
        card.append(list_box)

        return card, list_box, title_row

    # Rows #

    def _person_row(self, username, detail="", on_remove=None):

        row = Gtk.ListBoxRow()
        row.sd_username = username
        content = Gtk.Box(spacing=8)

        # The picture of the chat, with the status dot
        from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar  # pylint: disable=import-outside-toplevel

        from pynicotine.gtkgui.sdstatus import describe_person_status  # pylint: disable=import-outside-toplevel

        status = core.users.statuses.get(username, UserStatus.OFFLINE)
        avatar = PersonAvatar(username, size="small", status=status).widget
        avatar.set_tooltip_text(describe_person_status(status, self.window))
        content.append(avatar)

        content.append(new_label(username))

        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"))
            add_css_class(mark, "sd-users-mark")
            content.append(mark)

        content.append(new_label(detail, css_classes=("sd-t2", "numeric"), xalign=1, hexpand=True))

        if on_remove is not None:
            remove_button = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER,
                                       tooltip_text=_("Remove from list"))
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-row-remove")
            remove_button.connect("clicked", on_remove, username)
            content.append(remove_button)

        row.set_child(content)

        right_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        right_click.connect("pressed", self.on_person_right_click, username)
        row.add_controller(right_click)
        return row

    @staticmethod
    def _empty_row(text):

        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        row.set_child(new_label(text, css_classes=("sd-t2",), wrap=True))
        add_css_class(row, "sd-browse-home-empty")
        return row

    @staticmethod
    def _num_files(username):

        browsed_user = core.userbrowse.users.get(username)

        if browsed_user is not None and browsed_user.num_files:
            return browsed_user.num_files

        watched_user = core.users.watched.get(username)

        if watched_user is not None and watched_user.stats.num_files:
            return watched_user.stats.num_files

        return None

    def _watch(self, username):

        if username in self.watched:
            return

        self.watched.add(username)
        core.users.watch_user(username, context="sdbrowsehome")

    # Blocks #

    def refresh(self, *_args):

        if core.userbrowse is None:
            return

        self._refresh_recent()

    def _refresh_recent(self):

        from pynicotine.gtkgui.wishes import time_ago

        clear_box(self.recent_list)
        recent = get_recent()

        for username, timestamp in recent:
            self._watch(username)
            self.recent_list.append(self._person_row(username, time_ago(timestamp), on_remove=self.on_forget))

        if not recent:
            self.recent_list.append(self._empty_row(_("The people whose folders you browse will show up here.")))

        self.clear_button.set_visible(bool(recent))

        try:
            self.recent_list.disconnect_by_func(self.on_row_activated)
        except TypeError:
            pass

        self.recent_list.connect("row-activated", self.on_row_activated)

    # Actions #

    @staticmethod
    def on_row_activated(_list_box, row):

        username = getattr(row, "sd_username", None)

        if username:
            core.userbrowse.browse_user(username)

    def on_forget(self, _button, username):
        forget_browsed(username)
        self._refresh_recent()

    def on_clear_recent(self, *_args):
        forget_browsed()
        self._refresh_recent()

    def on_person_right_click(self, gesture, _num_press, pos_x, pos_y, username):
        """The person's menu, the same everywhere."""

        from gi.repository import GLib
        from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        if self.person_menu is None:
            self.person_menu = UserPopupMenu(self.window.application, tab_name="userbrowse")

        self.person_menu.update_model()
        self.person_menu.set_user(username)
        self.person_menu.toggle_user_items()

        row = gesture.get_widget()
        popover = Gtk.PopoverMenu(menu_model=self.person_menu.model, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(row)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(pos_x), int(pos_y), 1, 1
        popover.set_pointing_to(rectangle)
        popover.connect("closed", lambda popover: GLib.idle_add(popover.unparent))
        popover.popup()

    def on_user_status(self, msg):

        if msg.username in self.watched and self.recent_card.get_mapped():
            self.refresh()
