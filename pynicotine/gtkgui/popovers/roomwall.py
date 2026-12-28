# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.widgets.popover import Popover
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdbubbles import get_links_markup
from pynicotine.gtkgui.widgets.sdlinebreaks import add_no_hyphens
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.utils import open_uri


class RoomWall(Popover):
    """The notes that people leave in a room, one each, for whoever comes later. The same flyout as Activity: title,
    line, list, and at the bottom what you write yourself."""

    WIDTH = 360
    MIN_LIST_HEIGHT = 200
    MAX_LIST_HEIGHT = 360

    def __init__(self, window):

        self.room_name = None

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=self.WIDTH)
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=16, margin_end=16,
                         margin_top=12, margin_bottom=12)
        title_label = Gtk.Label(label=_("Room Wall"), xalign=0)
        add_css_class(title_label, "sd-subtitle")
        header.append(title_label)
        description_label = Gtk.Label(
            label=_("One note from each user, for whoever comes in later."), xalign=0, wrap=True, max_width_chars=40)
        add_css_class(description_label, "sd-t2")
        add_css_class(description_label, "sd-small")
        header.append(description_label)
        box.append(header)
        box.append(Gtk.Separator())

        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=4, margin_bottom=4)
        self.state = StateView(icon_name="sd-chat-symbolic")
        self.state.show_empty(_("The wall is empty"), _("Leave the first note."))
        self.stack = Gtk.Stack(vhomogeneous=False)
        self.stack.add_named(self.list_box, "list")
        self.stack.add_named(self.state.widget, "empty")
        box.append(Gtk.ScrolledWindow(
            child=self.stack, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
            min_content_height=round(self.MIN_LIST_HEIGHT * get_ui_scale()),
            max_content_height=round(self.MAX_LIST_HEIGHT * get_ui_scale())))
        box.append(Gtk.Separator())

        composer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=16, margin_end=16,
                           margin_top=12, margin_bottom=8)
        self.message_entry = Gtk.Entry(placeholder_text=_("Your note on the wall"), hexpand=True)
        self.message_entry.connect("changed", self.on_entry_changed)
        self.message_entry.connect("activate", self.on_post)
        composer.append(self.message_entry)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.post_button = Gtk.Button(label=_("Post"))
        add_css_class(self.post_button, "suggested-action")
        self.post_button.connect("clicked", self.on_post)
        self.remove_button = Gtk.Button(label=_("Delete my note"))
        self.remove_button.connect("clicked", self.on_remove)
        buttons.append(self.post_button)
        buttons.append(self.remove_button)
        composer.append(buttons)
        box.append(composer)

        super().__init__(window=window, content_box=box, show_callback=self._on_show)
        self.widget.set_has_arrow(False)
        add_css_class(self.widget, "sd-activity-popover")
        add_css_class(self.widget, "sd-room-wall")

        for event_name, callback in (
            ("room-ticker-added", self.on_tickers_changed),
            ("room-ticker-removed", self.on_tickers_changed),
            ("room-tickers", self.on_tickers_changed)
        ):
            events.connect(event_name, callback)

    def _get_tickers(self):

        room = core.chatrooms.joined_rooms.get(self.room_name)
        return room.tickers if room is not None else {}

    def _get_own_message(self):
        return self._get_tickers().get(core.users.login_username, "")

    def _create_row(self, username, message):

        row = Gtk.Box(spacing=12, margin_start=16, margin_end=16, margin_top=8, margin_bottom=8)
        avatar = PersonAvatar(username, size="small")
        avatar.widget.set_valign(Gtk.Align.START)
        row.append(avatar.widget)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        name_label = Gtk.Label(label=username, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(name_label, "sd-room-wall-name")

        if username == core.users.login_username:
            name_label.set_label(_("%s (you)") % username)
            texts.append(name_label)
        else:
            name_button = Gtk.Button(child=name_label, halign=Gtk.Align.START, tooltip_text=_("Open their profile"))
            add_css_class(name_button, "sd-link")
            add_css_class(name_button, "sd-inline-link")
            name_button.connect("clicked", self.on_name_clicked, username)
            texts.append(name_button)

        message_label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True,
                                  max_width_chars=36)
        add_no_hyphens(message_label)
        message_label.set_markup(get_links_markup(" ".join(message.splitlines())))
        message_label.connect("activate-link", self.on_activate_link)
        texts.append(message_label)
        row.append(texts)
        return row

    def update_list(self):

        tickers = self._get_tickers()
        clear_box(self.list_box)

        # The newest first
        for username, message in reversed(list(tickers.items())):
            self.list_box.append(self._create_row(username, message))

        self.stack.set_visible_child_name("list" if tickers else "empty")
        self.update_buttons()

    def update_buttons(self):

        message = self.message_entry.get_text().strip()
        own_message = self._get_own_message()

        self.post_button.set_sensitive(bool(message) and message != own_message)
        self.remove_button.set_visible(bool(own_message))

    def _set_own_message(self, message):

        login_username = core.users.login_username

        if not login_username or self.room_name not in core.chatrooms.joined_rooms:
            return

        # Shown at once; the server says it again later
        tickers = self._get_tickers()
        tickers.pop(login_username, None)

        if message:
            tickers[login_username] = message

        core.chatrooms.request_update_ticker(self.room_name, message)
        self.update_list()

    def on_entry_changed(self, *_args):
        self.update_buttons()

    def on_post(self, *_args):

        message = self.message_entry.get_text().strip()

        if message and message != self._get_own_message():
            self._set_own_message(message)

    def on_remove(self, *_args):
        self.message_entry.set_text("")
        self._set_own_message("")
        self.message_entry.grab_focus()

    def on_name_clicked(self, _button, username):

        page = self.window.chatrooms.pages.get(self.room_name)
        self.close()

        if page is not None:
            page.sd_show_member(username)

    def on_activate_link(self, _label, url):

        page = self.window.chatrooms.pages.get(self.room_name)
        self.close()

        if not url.startswith("slsk://") or page is None or not page.on_sd_link(url):
            open_uri(url)

        return True

    def on_tickers_changed(self, msg):
        if self.room_name is not None and msg.room_name == self.room_name and self.is_visible():
            self.update_list()

    def _on_show(self, *_args):

        self.message_entry.set_text(self._get_own_message())
        self.update_list()
        self.message_entry.grab_focus()
        self.message_entry.set_position(-1)
