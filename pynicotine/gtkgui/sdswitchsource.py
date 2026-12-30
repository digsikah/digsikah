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
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sddialogrows import DialogRow
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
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


def _label(text="", css_classes=()):

    label = Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return full_text_when_cut(label)


class SwitchSourceDialog(Dialog):

    WIDTH = 500  # in German and French the second line of a row needs it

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
        self.source_rows = {}  # (username, folder): its row, in the order they're shown
        self.token = None
        self.give_up_timer_id = None
        self.refresh_timer_id = None

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # The album, and in grey what's wrong with it
        explanation = explain_download(first)
        about = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        about.append(_label(downloads_view.get_album_name(self.folder_path), ("heading",)))
        num_files = len(self.wanted)
        details = [ngettext("%s file missing", "%s files missing", num_files) % humanize(num_files)]

        if explanation is not None and core.users.login_status != UserStatus.OFFLINE:
            # Without connection the page under it already says so
            details.insert(0, explanation[0])

        self.about_label = _label(" · ".join(details), ("dim-label", "sd-small"))
        about.append(self.about_label)
        box.append(about)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pointer = Gtk.EventControllerMotion()
        self.pointer.connect("leave", self.on_pointer_left)
        self.rows.add_controller(self.pointer)
        self.waiting_row = self._create_waiting_row()
        rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        rows_box.append(self.rows)
        rows_box.append(self.waiting_row)
        self.state = StateView()
        self.stack = Gtk.Stack(vhomogeneous=False)
        self.stack.add_named(rows_box, "rows")
        self.stack.add_named(self.state.widget, "state")
        card.append(self.stack)
        box.append(card)

        # Only once there's someone to choose: before, it's about nobody
        hint = Gtk.Label(xalign=0, wrap=True, label=(
            _("Only those who have it in the same quality or better are shown.") if num_files == 1 else
            _("Only those with the %s files in the same quality or better are shown.") % humanize(num_files)))
        add_css_class(hint, "dim-label")
        self.hint_box = card_text(hint)
        self.hint_box.set_visible(False)
        box.append(self.hint_box)

        self.search_button = Gtk.Button(label=_("Do a full search"))
        self.search_button.connect("clicked", self.on_full_search)
        close_button = Gtk.Button(label=_("Close"))
        close_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=downloads_view.window.application,
            content_box=sd_content_dialog_box(
                _("Switch source"), box, (self.search_button, close_button), even_buttons=False),
            default_button=close_button,
            title=_("Switch source"),
            width=self.WIDTH,
            resizable=False,
            close_callback=self.on_close
        )
        sd_content_dialog_finish(self)

        events.connect("hidden-search-response", self.on_search_response)
        self.start_search()

    # Searching #

    def start_search(self):

        self.token = core.search.do_hidden_search(search_term_for(self.folder_path))

        if self.token is None:
            self.state.show_empty(_("You're not connected"), _("Connect to look for other sources."),
                                  icon_name="sd-globe-symbolic")
            self.stack.set_visible_child_name("state")
            return

        self.state.show_waiting(_("Looking for who else has it…"))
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

        if self.source_rows:
            self.waiting_row.set_visible(False)
        else:
            self.state.show_empty(
                _("Nobody else has this folder right now"),
                _("Try again later, or do a full search to look for other versions."),
                icon_name="sd-search-symbolic")
            self.stack.set_visible_child_name("state")
            add_css_class(self.search_button, "suggested-action")

        self._fit_dialog()
        return False

    def refresh_rows(self):

        self.refresh_timer_id = None
        self._show_sources()
        return False

    def on_pointer_left(self, *_args):
        self._show_sources()

    def _show_sources(self):

        sources = {
            (source["username"], source["folder_path"]): source
            for source in find_sources(self.wanted, self.responses,
                                       exclude_users={self.old_username, core.users.login_username})
        }
        keys = list(sources)

        if self.pointer.contains_pointer():
            # Nothing moves under the pointer, or you'd click someone else: the new ones go after those in sight, and
            # to their place when the pointer leaves
            keys = [*self.source_rows, *(key for key in keys if key not in self.source_rows)]

        keys = keys[:MAX_SOURCES]

        if not keys or keys == list(self.source_rows):
            return

        for key, row in self.source_rows.items():
            if key not in keys:
                self.rows.remove(row)

        rows = {}
        previous_row = None

        for key in keys:
            row = self.source_rows.get(key)

            if row is None:
                row = self._create_row(sources[key])
                self.rows.append(row)

            self.rows.reorder_child_after(row, previous_row)
            row.line.set_visible(previous_row is not None)

            if previous_row is None:
                add_css_class(row.button, "suggested-action")
            else:
                remove_css_class(row.button, "suggested-action")

            rows[key] = previous_row = row

        self.source_rows = rows
        self.waiting_row.set_visible(self.token is not None)
        self.hint_box.set_visible(True)
        self.stack.set_visible_child_name("rows")
        self._fit_dialog()

    def _fit_dialog(self):
        """On Windows a dialog keeps the height it opened with, and there are more rows than when it opened."""

        if self.widget.get_visible():
            self._sd_fit_body()
            self.widget.set_default_size(self.default_width, -1)

    @staticmethod
    def _create_waiting_row():

        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        row.append(Gtk.Separator())
        content = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=12, margin_end=12)
        spinner = Spinner(size=20)
        spinner.set_spinning(True)
        # Under the pictures, and its text under the names
        spinner_box = Gtk.CenterBox(center_widget=spinner)
        spinner_box.set_size_request(32, -1)
        content.append(spinner_box)
        content.append(_label(_("Still looking for more…"), ("dim-label", "sd-small")))
        row.append(content)
        return row

    def _create_row(self, source):

        from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar  # pylint: disable=import-outside-toplevel

        username = source["username"]
        album_quality = get_album_quality([
            (virtual_path, attributes) for virtual_path, _size, attributes in source["files"].values()])

        if source["has_free_slot"]:
            when = _("No queue")
        else:
            when = _("Queue: %s ahead") % humanize(source["queue_length"])

        details = _label(css_classes=("dim-label", "sd-small"))
        details.set_markup(" · ".join(part for part in (
            GLib.markup_escape_text(when), format_album_quality(album_quality, markup=True),
            GLib.markup_escape_text(human_speed(source["speed"]))) if part))
        explanation = explain_album_quality(album_quality)

        if explanation is not None:
            details.set_tooltip_text(explanation)

        button = Gtk.Button(label=_("Switch"), tooltip_text=elide_before_name(
            _("Ask them for what's missing and take it off %s's queue") % self.old_username, self.old_username))
        button.connect("clicked", self.on_switch, source)

        # Without the dot of who is connected: whoever answers a search is
        content = DialogRow(PersonAvatar(username, size="small").widget, button, title=username, text_widget=details)
        content.widget.set_margin_start(12)
        content.widget.set_margin_end(12)

        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        row.line = Gtk.Separator()
        row.button = button
        row.append(row.line)
        row.append(content.widget)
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
