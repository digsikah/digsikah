# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.columnview import explain_missing_quality
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import SD_DIALOG_MARGIN
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddialogrows import dialog_row_icon
from pynicotine.gtkgui.widgets.sddialogrows import DialogRow
from pynicotine.gtkgui.widgets.sddialogrows import DialogRows
from pynicotine.gtkgui.widgets.sdlinebreaks import ZERO_WIDTH_SPACE
from pynicotine.gtkgui.widgets.sdlinebreaks import add_no_hyphens
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_path
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.i18n import elide_before_name
from pynicotine.utils import encode_path
from pynicotine.utils import human_length
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize
from pynicotine.utils import open_folder_path


class PlaceRow(DialogRow):
    """Where the file is, or who it comes from, and where to go from there."""

    def __init__(self, start_widget, action_icon_name, action_text, callback):

        self.text = ""
        self.text_label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True)
        add_no_hyphens(self.text_label)
        self.text_label.connect("copy-clipboard", self.on_copy_text)

        for css_class in ("sd-t2", "sd-small", "sd-path"):
            add_css_class(self.text_label, css_class)

        self.button = Gtk.Button(icon_name=action_icon_name, tooltip_text=action_text)
        add_css_class(self.button, "sd-icon-button")
        self.button.connect("clicked", callback)
        super().__init__(start_widget, self.button, text_widget=self.text_label)

    def set_text(self, title, text, path=""):

        self.text = text
        self.title_label.set_text(title)
        self.text_label.set_text(text.replace(path, tie_path(path)) if path else text)
        self.text_label.set_visible(bool(text))

    def on_copy_text(self, label, *_args):
        """A copied path is the real one, without the characters that say where its lines break."""

        shown_text = label.get_text()
        is_selected, start, end = label.get_selection_bounds()

        if not is_selected or shown_text == self.text:
            return

        start -= shown_text.count(ZERO_WIDTH_SPACE, 0, start)
        end -= shown_text.count(ZERO_WIDTH_SPACE, 0, end)

        label.stop_emission_by_name("copy-clipboard")
        clipboard.copy_text(self.text[start:end], notify=False)


class FileProperties(Dialog):

    def __init__(self, application):

        self.properties = {}
        self.total_size = 0
        self.total_length = 0
        self.current_index = 0

        body = self._create_body()
        content = sd_content_dialog_box("", body, ())

        # The buttons of the rows are under the ×, with their icons at the edge of the text and the lines
        body.set_margin_end(SD_DIALOG_MARGIN - 8)

        # The name of the file is the title, as in File Explorer
        self.name_label = content.sd_title_label
        self.name_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        add_no_hyphens(self.name_label)
        self.name_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.name_label.set_lines(2)
        full_text_when_cut(self.name_label)
        content.append(self._create_pager())

        # With the 8 px under the last row, the 16 of the other sides
        content.sd_body_scrolled.set_margin_bottom(SD_DIALOG_MARGIN - 8)

        super().__init__(
            application=application,
            content_box=content,
            default_button=content.sd_close_button,
            title=_("File Properties"),
            width=480,
            resizable=False
        )
        sd_content_dialog_finish(self)

        Accelerator("<Alt>Left", self.widget, self.on_previous)
        Accelerator("<Alt>Right", self.widget, self.on_next)

    def _create_pager(self):
        """Several files selected: the arrows to go through them, which one is shown, and all of them together. At the
        bottom, below the places."""

        self.pager = Gtk.Box(spacing=4, margin_start=8, margin_end=16, margin_bottom=8)

        for icon_name, tooltip_text, callback in (
            ("sd-chevron-left-symbolic", _("Previous File"), self.on_previous),
            ("sd-chevron-right-symbolic", _("Next File"), self.on_next)
        ):
            button = Gtk.Button(icon_name=icon_name, tooltip_text=tooltip_text, valign=Gtk.Align.CENTER)
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", callback)
            self.pager.append(button)

        self.pager_label = Gtk.Label(xalign=0, margin_start=4, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(self.pager_label, "sd-t2")
        self.pager.append(self.pager_label)
        return self.pager

    def _create_body(self):

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        self.quality_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
        add_css_class(self.quality_label, "sd-t2")
        self.quality_note = Gtk.Label(xalign=0, wrap=True)
        add_css_class(self.quality_note, "sd-t2")
        add_css_class(self.quality_note, "sd-small")

        quality_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_end=8)
        quality_box.append(self.quality_label)
        quality_box.append(readable_text(self.quality_note))
        body.append(quality_box)

        self.places = DialogRows(end_space=8)

        self.computer_row = PlaceRow(
            dialog_row_icon("sd-fl-desktop-symbolic"), "sd-folder-open-symbolic", _("Open folder"),
            self.on_open_folder)
        self.folder_row = PlaceRow(
            dialog_row_icon("sd-folder-symbolic"), "sd-fl-folder-arrow-right-symbolic", _("Show in their folders"),
            self.on_browse_folder)
        self.avatar = PersonAvatar("", size="small")
        self.user_row = PlaceRow(
            self.avatar.widget, "sd-person-symbolic", _("View profile"), self.on_user_profile)

        for row in (self.computer_row, self.folder_row, self.user_row):
            self.places.append(row)

        body.append(self.places.widget)
        return body

    def update_pager(self):

        num_files = len(self.properties)
        self.pager.set_visible(num_files > 1)

        parts = [
            _("%(num)s of %(total)s") % {"num": humanize(self.current_index + 1), "total": humanize(num_files)},
            _("%s in total") % human_size(self.total_size)
        ]

        if self.total_length:
            parts.append(human_length(self.total_length))

        self.pager_label.set_text(" · ".join(parts))

    def update_current_file(self):
        """Updates the UI with properties for the selected file."""

        properties = self.properties[self.current_index]
        username = properties["user"]
        size = properties["size"]
        attributes = properties["file_attributes"]
        real_folder_path = properties.get("real_folder_path") or ""
        is_own = properties.get("is_own") or username == config.sections["server"]["login"]

        self.name_label.set_text(properties["basename"])

        # In the same words as the lists
        parts = [format_quality(properties["basename"], attributes)]

        if attributes is not None and attributes.length:
            parts.append(human_length(attributes.length))

        parts.append(human_size(size))
        self.quality_label.set_text(" · ".join(parts))
        self.quality_label.set_tooltip_text(_("%s bytes") % humanize(size))

        is_missing = properties.get("is_missing", False)
        has_file = bool(properties.get("real_path")) and not is_missing
        note = explain_missing_quality(
            properties["basename"], attributes, username=None if is_own or has_file else username,
            is_saved=properties.get("is_saved", True), is_missing=is_missing)
        self.quality_note.set_text(note or "")
        self.quality_note.set_visible(bool(note))

        # The name too when the file was saved with another one
        real_path = properties.get("real_path") or ""
        shown_path = real_folder_path if os.path.basename(real_path) in ("", properties["basename"]) else real_path

        if is_missing:
            self.computer_row.set_text(
                _("It's no longer in its folder"), _("Moved, renamed or deleted. It was at %s") % shown_path,
                path=shown_path)
        else:
            self.computer_row.set_text(
                _("On this computer") if properties.get("is_saved", True) else _("Will be saved on this computer"),
                shown_path, path=shown_path)

        self.computer_row.widget.get_parent().set_visible(bool(real_folder_path))
        self.computer_row.button.set_sensitive(
            bool(real_folder_path) and os.path.isdir(encode_path(real_folder_path)))

        self.folder_row.set_text(
            _("In your shared folders") if is_own else elide_before_name(
                _("In the folders of %s") % username, username),
            properties["virtual_folder_path"], path=properties["virtual_folder_path"])

        # A file of ours is in one place: its folder on this computer already says it
        self.folder_row.widget.get_parent().set_visible(not (is_own and real_folder_path))
        self.folder_row.button.set_visible(not is_own)

        # Who it comes from, or who it goes to
        queue_position = properties.get("queue_position", 0)
        speed = properties.get("speed", 0)
        details = [core.network_filter.COUNTRIES.get(properties.get("country_code"))]

        if speed:
            details.append(human_speed(speed))

        if queue_position:
            details.append(_("Queue: %s") % humanize(queue_position))

        if properties.get("is_upload"):
            details.insert(0, _("Downloaded this file from you") if properties.get("is_finished")
                           else _("Asked you for this file"))

        self.avatar.set_username(username)
        self.user_row.set_text(username, " · ".join(detail for detail in details if detail))
        self.user_row.widget.get_parent().set_visible(username != config.sections["server"]["login"])

        self.update_pager()

    def update_properties(self, properties, total_size=0, total_length=0):

        self.properties = properties
        self.total_size = total_size
        self.total_length = total_length
        self.current_index = 0

        self.update_current_file()

    def _show_file(self, index):

        self.current_index = index % len(self.properties)
        self.update_current_file()

    def on_previous(self, *_args):
        self._show_file(self.current_index - 1)
        return True

    def on_next(self, *_args):
        self._show_file(self.current_index + 1)
        return True

    def on_open_folder(self, *_args):
        open_folder_path(self.properties[self.current_index]["real_folder_path"])

    def on_browse_folder(self, *_args):

        properties = self.properties[self.current_index]
        self.close()
        core.userbrowse.browse_user(
            properties["user"], path="\\".join((properties["virtual_folder_path"], properties["basename"])))

    def on_user_profile(self, *_args):

        username = self.properties[self.current_index]["user"]
        self.close()
        core.userinfo.show_user(username)
