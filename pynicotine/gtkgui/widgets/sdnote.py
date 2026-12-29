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
from pynicotine.utils import show_file_in_folder as show_file

BUTTON_TIME = 1500  # ms
SHORT_TIME = 1500   # one word: "Copied"
LONG_TIME = 3000    # a sentence
ERROR_TIME = 6000   # what went wrong and what to do
ACTION_TIME = 10000  # with a button: time to read it and get there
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
    BOTTOM_GAP = 8

    def __init__(self, anchor, player_bar=None):
        """anchor: the status bar. player_bar: the small player, that goes over it. The note doesn't cover it."""

        self.anchor = anchor
        self.player_bar = player_bar
        self.timer_id = None
        self.image = Gtk.Image()
        self.label = Gtk.Label()
        self.callback = None
        self.button = Gtk.Button(visible=False, margin_start=6)
        add_css_class(self.button, "sd-row-neutral")
        self.button.connect("clicked", self.on_button)

        box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        box.append(self.image)
        box.append(self.label)
        box.append(self.button)

        self.popover = Gtk.Popover(child=box, autohide=False, has_arrow=False, can_focus=False,
                                   can_target=False, position=Gtk.PositionType.TOP)
        add_css_class(self.popover, "sd-note")
        self.popover.set_parent(anchor)

        Note.current = self
        clipboard.add_copy_listener(self.show_copied)

    def show_copied(self):
        self.show(_("Copied"), show_time=SHORT_TIME)

    def on_button(self, *_args):

        callback = self.callback

        if self.timer_id:
            GLib.source_remove(self.timer_id)

        self.hide()

        if callback is not None:
            callback()

    def show(self, text, icon_name=CHECK_ICON, show_time=LONG_TIME, button_label=None, callback=None,
             flyout=None):
        """button_label, callback: what to do next, when there's something to do. flyout: see show_note()."""

        is_in_flyout = flyout is not None and flyout.get_mapped()
        anchor = flyout.get_child() if is_in_flyout else self._get_anchor()

        if anchor is None:
            return

        if self.timer_id:
            GLib.source_remove(self.timer_id)

        self.image.set_from_icon_name(icon_name)
        self.label.set_label(text)
        self.callback = callback
        self.button.set_label(button_label or "")
        self.button.set_visible(bool(button_label))
        self.popover.set_can_target(bool(button_label))
        self.popover.set_can_focus(bool(button_label))
        remove_css_class(self.popover, "sd-note-out")

        # Centred above the status bar
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = anchor.get_width() // 2, 0, 1, 1

        if is_in_flyout:
            rectangle.y = anchor.get_height()

        elif anchor is not self.anchor:
            rectangle.y = max(0, anchor.get_height() - self.anchor.get_height() - self.BOTTOM_GAP)

        if not is_in_flyout and self.player_bar is not None and self.player_bar.get_mapped():
            is_ok, bounds = self.player_bar.compute_bounds(anchor)

            if is_ok:
                rectangle.y = min(rectangle.y, int(bounds.get_y()) - self.BOTTOM_GAP)

        if self.popover.get_parent() is not anchor:
            self.popover.popdown()
            self.popover.unparent()
            self.popover.set_parent(anchor)

        self.popover.set_position(Gtk.PositionType.BOTTOM if is_in_flyout else Gtk.PositionType.TOP)
        self.popover.set_pointing_to(rectangle)
        self.popover.popup()
        self.timer_id = GLib.timeout_add(show_time, self.fade_out)

    def _get_anchor(self):
        """The status bar, or the whole window where there is none, as in your profile. None with the window hidden."""

        if self.anchor.get_mapped():
            return self.anchor

        window = self.anchor.get_root()
        content = window.get_child() if window is not None else None
        return content if content is not None and content.get_mapped() else None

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


def show_note(text, icon_name=CHECK_ICON, undo=None, flyout=None):
    """undo: puts back what you have just taken away. The note then waits longer, with its button. flyout: the one that
    is still open, if the click was in it. The note hangs from it: anywhere else, the click on Undo would only close
    the flyout."""

    if Note.current is None:
        return

    if undo is None:
        Note.current.show(text, icon_name)
    else:
        Note.current.show(text, icon_name, show_time=ACTION_TIME, button_label=_("Undo"), callback=undo,
                          flyout=flyout)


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


def show_partial_folder_note():

    if Note.current is not None:
        Note.current.show(_("Only the files found by Search were added: the list of the folder didn't arrive"),
                          INFO_ICON, show_time=ERROR_TIME)


def show_access_note(username, results):
    """Downloading something locked is what asks for it. Nobody has been asked while one of the two is offline."""

    if True in results and UserStatus.OFFLINE not in (core.users.login_status, core.users.statuses.get(username)):
        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            show_note(_("Access requested"))

        elif Note.current is not None:
            # Other programs say no to the download without telling anyone that you asked
            Note.current.show(
                _("Access requested, but %s may not notice it") % username, INFO_ICON, show_time=ACTION_TIME,
                button_label=_("Message"), callback=lambda: core.privatechat.show_user(username))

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


def show_file_in_folder(file_path):
    """The folder of a file, with the file selected on Windows."""

    if os.path.isfile(encode_path(file_path)):
        show_file(file_path)
    else:
        open_folder(os.path.dirname(file_path))


def open_folder(folder_path):

    if folder_path and os.path.isdir(encode_path(folder_path)):
        open_folder_path(folder_path)
    else:
        show_note(_("Folder not found: moved, renamed or deleted"), INFO_ICON)
