# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Saying that a click worked when nothing else on the screen does: a small note above the status bar that fades away
by itself, like a TeachingTip of WinUI without a target, and a button that shows ✓ for a moment, like the CopyButton
of PowerToys."""

import os

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import encode_path
from pynicotine.utils import humanize
from pynicotine.utils import open_file_path
from pynicotine.utils import open_folder_path

BUTTON_TIME = 1500  # ms
SHORT_TIME = 1500   # one word: "Copied"
LONG_TIME = 3000    # a sentence
ERROR_TIME = 6000   # what went wrong and what to do
FADE_TIME = 167     # as in the CSS

CHECK_ICON = "sd-checkmark-symbolic"
INFO_ICON = "sd-info-symbolic"
ERROR_ICON = "sd-error-circle-symbolic"


def confirm_on_button(button, text=None):
    """Turns the button into ✓ and the text (or only ✓) for a moment, keeping its width."""

    if getattr(button, "sd_confirm_timer", None):
        GLib.source_remove(button.sd_confirm_timer)
    else:
        box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        box.append(Gtk.Image(icon_name=CHECK_ICON))

        if text:
            box.append(Gtk.Label(label=text))

        button.sd_confirm_child = button.get_child()
        button.set_size_request(button.get_width(), -1)
        button.set_child(box)

    def restore():
        button.set_child(button.sd_confirm_child)
        button.set_size_request(-1, -1)
        button.sd_confirm_timer = None
        return False

    button.sd_confirm_timer = GLib.timeout_add(BUTTON_TIME, restore)


class Note:
    """The note above the status bar. There is one, and a new text replaces the one on show."""

    current = None

    def __init__(self, anchor):

        self.anchor = anchor
        self.timer_id = None
        self.image = Gtk.Image()
        self.label = Gtk.Label()

        box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        box.append(self.image)
        box.append(self.label)

        self.popover = Gtk.Popover(child=box, autohide=False, has_arrow=False, can_focus=False,
                                   can_target=False, position=Gtk.PositionType.TOP)
        add_css_class(self.popover, "sd-note")
        self.popover.set_parent(anchor)

        Note.current = self
        clipboard.add_copy_listener(self.show_copied)

    def show_copied(self):
        self.show(_("Copied"), show_time=SHORT_TIME)

    def show(self, text, icon_name=CHECK_ICON, show_time=LONG_TIME):

        if not self.anchor.get_mapped():
            return

        if self.timer_id:
            GLib.source_remove(self.timer_id)

        self.image.set_from_icon_name(icon_name)
        self.label.set_label(text)
        remove_css_class(self.popover, "sd-note-out")

        # Centred above the status bar
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = self.anchor.get_width() // 2, 0, 1, 1
        self.popover.set_pointing_to(rectangle)
        self.popover.popup()
        self.timer_id = GLib.timeout_add(show_time, self.fade_out)

    def fade_out(self):
        add_css_class(self.popover, "sd-note-out")
        self.timer_id = GLib.timeout_add(FADE_TIME, self.hide)
        return False

    def hide(self):
        self.timer_id = None
        self.popover.popdown()
        return False

    def destroy(self):

        if self.timer_id:
            GLib.source_remove(self.timer_id)
            self.timer_id = None

        if Note.current is self:
            Note.current = None

        self.popover.unparent()


def show_note(text, icon_name=CHECK_ICON):

    if Note.current is not None:
        Note.current.show(text, icon_name)


def show_error_note(text):

    if Note.current is not None:
        Note.current.show(text, ERROR_ICON, show_time=ERROR_TIME)


def show_download_note(results):
    """results: what enqueue_download answered for each file. Returns whether something was added."""

    num_added = results.count(True)

    if num_added:
        show_note(ngettext("%s file added to Downloads", "%s files added to Downloads", num_added)
                  % humanize(num_added))

    elif False in results:
        show_note(_("Already in Downloads"), INFO_ICON)

    elif results:
        # Left out by your download filters, or already on this computer
        show_note(_("Nothing new to download"), INFO_ICON)

    return bool(num_added)


def show_access_note(username, results):
    """Downloading something locked is what asks for it. Nobody has been asked while one of the two is offline."""

    if True in results and UserStatus.OFFLINE not in (core.users.login_status, core.users.statuses.get(username)):
        show_note(_("Access requested"))
        return

    show_download_note(results)


def show_saved_note(is_saved):

    if is_saved:
        show_note(_("File saved"))
    else:
        show_error_note(_("Couldn't save the file. Try another folder."))


def open_file(file_path):
    """Opens a file of yours, or says why it can't: moved or deleted outside Digsikah, nothing would happen."""

    if file_path and os.path.isfile(encode_path(file_path)):
        open_file_path(file_path)
    else:
        show_note(_("File not found: moved, renamed or deleted"), INFO_ICON)


def open_folder(folder_path):

    if folder_path and os.path.isdir(encode_path(folder_path)):
        open_folder_path(folder_path)
    else:
        show_note(_("Folder not found: moved, renamed or deleted"), INFO_ICON)
