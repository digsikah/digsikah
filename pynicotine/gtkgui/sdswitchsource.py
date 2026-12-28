# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Switch source: for a download that is stuck, who else has the same album folder, with every file you still need,
in the same quality or better, sorted by who gives it to you first. One click moves the files there and takes the
old ones off the list. Never on its own."""

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.columnview import explain_album_quality
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.i18n import elide_before_name
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsources import find_sources
from pynicotine.sdsources import search_term_for
from pynicotine.sdsources import split_path
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import TransferStatus
from pynicotine.utils import human_speed
from pynicotine.utils import humanize

MAX_SOURCES = 5
GIVE_UP_SECONDS = 25
DONE_STATUSES = {TransferStatus.FINISHED, TransferStatus.TRANSFERRING}


def _label(text="", css_classes=(), width=0, hexpand=False):

    label = Gtk.Label(label=text, xalign=0, hexpand=hexpand, ellipsize=Pango.EllipsizeMode.END)

    if width:
        # Exactly this wide, so the columns line up with the header: without a maximum, a long text
        # would ask for more and push the next columns
        label.set_size_request(width, -1)
        label.set_max_width_chars(1)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


class SwitchSourceDialog(Dialog):

    COLUMNS = ((_("Quality"), 170), (_("When it starts"), 130), (_("Speed"), 80), ("", 96))

    def __init__(self, downloads_view, transfers):

        from pynicotine.gtkgui.sdstatus import explain_download  # pylint: disable=import-outside-toplevel

        self.downloads_view = downloads_view
        first = transfers[0]
        self.old_username = first.username
        self.folder_path = split_path(first.virtual_path)[0]
        # Every file of the album that hasn't arrived yet, from the same user and folder
        self.transfers = [
            transfer for transfer in core.downloads.transfers.values()
            if transfer.username == self.old_username and transfer.status not in DONE_STATUSES
            and split_path(transfer.virtual_path)[0] == self.folder_path
        ] or list(transfers)
        self.wanted = [(split_path(transfer.virtual_path)[1], split_path(transfer.virtual_path)[2],
                        transfer.file_attributes) for transfer in self.transfers]
        self.responses = []
        self.token = None
        self.give_up_timer_id = None
        self.refresh_timer_id = None

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        explanation = explain_download(first)
        self.reason = (explanation[0] + ". ") if explanation is not None else ""
        self.album = downloads_view.get_album_name(self.folder_path)
        self.intro_label = Gtk.Label(xalign=0, wrap=True, max_width_chars=70)
        self.update_intro()
        box.append(self.intro_label)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        header = Gtk.Box(spacing=12, margin_start=12, margin_end=12, margin_top=6, margin_bottom=6)
        user_title = _label(_("User"), ("dim-label", "sd-small"), hexpand=True)
        user_title.set_margin_start(44)  # as the names, after the picture
        header.append(user_title)

        for title, width in self.COLUMNS:
            header.append(_label(title, ("dim-label", "sd-small"), width))

        card.append(header)
        card.append(Gtk.Separator())
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.state = StateView()
        self.stack = Gtk.Stack(vhomogeneous=False)
        self.stack.add_named(self.rows, "rows")
        self.stack.add_named(self.state.widget, "state")
        card.append(self.stack)
        box.append(card)

        hint = Gtk.Label(
            label=elide_before_name(
                _("When you switch, the files that are missing are asked from the new user and taken off the "
                  "list and %s's queue. Nothing changes on its own: you choose.") % self.old_username,
                self.old_username),
            xalign=0, wrap=True, max_width_chars=70)
        add_css_class(hint, "dim-label")
        box.append(hint)

        search_button = Gtk.Button(label=_("Do a full search"))
        search_button.connect("clicked", self.on_full_search)
        close_button = Gtk.Button(label=_("Close"))
        close_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=downloads_view.window.application,
            content_box=sd_content_dialog_box(
                _("Switch source"), box, (search_button, close_button), even_buttons=False),
            default_button=close_button,
            title=_("Switch source"),
            width=700,
            resizable=False,
            close_callback=self.on_close
        )
        sd_content_dialog_finish(self)

        events.connect("hidden-search-response", self.on_search_response)
        self.start_search()

    def update_intro(self, has_sources=False):
        """What it's about. "These users have it" only once there are some: before, there's nobody under it."""

        if not has_sources:
            text = self.album

            if self.reason and core.users.login_status != UserStatus.OFFLINE:
                # Without connection the page under it already says so
                text = f"{self.album}. {self.reason}".strip()

        elif len(self.wanted) == 1:
            text = _("%(album)s. %(reason)sThese users have the same file, with the same quality or better:") % {
                "album": self.album, "reason": self.reason}
        else:
            text = _("%(album)s. %(reason)sThese users have the same folder, with the %(num)s files and the same "
                     "quality or better:") % {
                "album": self.album, "reason": self.reason, "num": humanize(len(self.wanted))}

        self.intro_label.set_text(text)

    # Searching #

    def start_search(self):

        self.token = core.search.do_hidden_search(search_term_for(self.folder_path))

        if self.token is None:
            self.state.show_empty(_("You're not connected"), _("Connect to look for other sources."),
                                  icon_name="sd-globe-symbolic")
            self.stack.set_visible_child_name("state")
            return

        self.state.show_waiting(_("Looking for the same album…"))
        self.stack.set_visible_child_name("state")
        self.give_up_timer_id = GLib.timeout_add_seconds(GIVE_UP_SECONDS, self.on_give_up)

    def on_search_response(self, msg):

        if msg.token != self.token:
            return

        files = [(file.path, file.size, file.attributes) for file in msg.public_files]
        self.responses.append((msg.username, msg.slot_available, msg.num_queued_uploads, msg.upload_speed, files))

        # Many answers come together: the list is redone at most every half a second
        if self.refresh_timer_id is None:
            self.refresh_timer_id = GLib.timeout_add(500, self.refresh_rows)

    def on_give_up(self):

        self.give_up_timer_id = None

        if self.token is not None:
            core.search.remove_hidden_search(self.token)
            self.token = None

        if not self.rows.get_first_child():
            self.state.show_empty(
                _("Nobody else has this folder right now"),
                _("Try again later, or do a full search to look for other versions."),
                icon_name="sd-search-symbolic")
            self.stack.set_visible_child_name("state")

        return False

    def refresh_rows(self):

        self.refresh_timer_id = None
        sources = find_sources(self.wanted, self.responses, exclude_users={self.old_username,
                                                                           core.users.login_username})

        child = self.rows.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.rows.remove(child)
            child = next_child

        for index, source in enumerate(sources[:MAX_SOURCES]):
            if index:
                self.rows.append(Gtk.Separator())

            self.rows.append(self._create_row(source, is_first=(index == 0)))

        if sources:
            self.update_intro(has_sources=True)
            self.stack.set_visible_child_name("rows")

        return False

    def _create_row(self, source, is_first):

        from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar  # pylint: disable=import-outside-toplevel

        username = source["username"]
        row = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=12, margin_end=12)
        avatar = PersonAvatar(username, size="small", status=core.users.statuses.get(username)).widget
        avatar.set_valign(Gtk.Align.CENTER)
        row.append(avatar)
        row.append(_label(username, ("heading",), hexpand=True))

        album_quality = get_album_quality([
            (virtual_path, attributes) for virtual_path, _size, attributes in source["files"].values()])
        quality = _label(width=self.COLUMNS[0][1])
        quality.set_markup(format_album_quality(album_quality, markup=True))
        explanation = explain_album_quality(album_quality)

        if explanation is not None:
            quality.set_tooltip_text(explanation)
        else:
            full_text_when_cut(quality)

        row.append(quality)

        if source["has_free_slot"]:
            when = _("Now (no queue)")
        else:
            when = _("Queue: %s ahead") % humanize(source["queue_length"])

        row.append(_label(when, width=self.COLUMNS[1][1]))
        row.append(_label(human_speed(source["speed"]), ("dim-label",), self.COLUMNS[2][1]))

        button = Gtk.Button(label=_("Switch"), valign=Gtk.Align.CENTER)
        button.set_size_request(self.COLUMNS[3][1], -1)

        if is_first:
            add_css_class(button, "suggested-action")

        button.connect("clicked", self.on_switch, source)
        row.append(button)
        return row

    # Actions #

    def on_switch(self, _button, source):

        username = source["username"]

        for index, (virtual_path, size, attributes) in source["files"].items():
            old_transfer = self.transfers[index]
            core.downloads.enqueue_download(username, virtual_path, folder_path=old_transfer.folder_path,
                                            size=size, file_attributes=attributes, from_folder=len(source["files"]) > 1)

        core.downloads.clear_downloads(downloads=[self.transfers[index] for index in source["files"]])
        self.close()

    def on_full_search(self, *_args):

        self.downloads_view.search_album(self.folder_path, self.transfers)
        self.close()

    def on_close(self, *_args):

        events.disconnect("hidden-search-response", self.on_search_response)

        for timer_id in (self.give_up_timer_id, self.refresh_timer_id):
            if timer_id is not None:
                GLib.source_remove(timer_id)

        self.give_up_timer_id = self.refresh_timer_id = None

        if self.token is not None:
            core.search.remove_hidden_search(self.token)
            self.token = None
