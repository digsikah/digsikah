# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import human_length
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize


class FileProperties(Dialog):

    def __init__(self, application):

        self.properties = {}
        self.total_size = 0
        self.total_length = 0
        self.current_index = 0
        self.rows = {}

        close_button = Gtk.Button(label=_("Close"))
        close_button.connect("clicked", lambda *_args: self.close())
        content = sd_content_dialog_box(_("File Properties"), self._create_body(), (close_button,))

        super().__init__(
            application=application,
            content_box=content,
            default_button=close_button,
            title=_("File Properties"),
            width=540,
            resizable=False
        )
        sd_content_dialog_finish(self)

        Accelerator("<Alt>Left", self.widget, self.on_previous)
        Accelerator("<Alt>Right", self.widget, self.on_next)

    def _create_body(self):

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=8, margin_start=24, margin_end=24)

        # Several files selected: which one is shown, all of them together, and the arrows to go through them
        self.pager = Gtk.Box(spacing=8)
        self.pager_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(self.pager_label, "sd-t2")
        self.pager.append(self.pager_label)

        for icon_name, tooltip_text, callback in (
            ("go-previous-symbolic", _("Previous File"), self.on_previous),
            ("go-next-symbolic", _("Next File"), self.on_next)
        ):
            button = Gtk.Button(icon_name=icon_name, tooltip_text=tooltip_text, valign=Gtk.Align.CENTER)
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", callback)
            self.pager.append(button)

        body.append(self.pager)

        grid = Gtk.Grid(column_spacing=16, row_spacing=8)

        for index, (key, title) in enumerate((
            ("name", _("Name")),
            ("size", _("Size")),
            ("quality", _("Quality")),
            ("length", _("Duration")),
            ("folder", _("Folder")),
            ("path", _("On this computer")),
            ("user", _("User")),
            ("country", _("Country")),
            ("speed", _("Last Speed")),
            ("queue", _("In Queue"))
        )):
            value_label = Gtk.Label(xalign=0, yalign=0, hexpand=True, selectable=True)
            value_label.set_wrap(True)
            value_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            title_label = Gtk.Label(label=title, xalign=0, yalign=0, mnemonic_widget=value_label)
            add_css_class(title_label, "sd-t2")
            grid.attach(title_label, 0, index, 1, 1)
            grid.attach(value_label, 1, index, 1, 1)
            self.rows[key] = (title_label, value_label)

        for key in ("name", "folder", "path"):
            add_css_class(self.rows[key][1], "sd-path")

        body.append(grid)
        return body

    def _set_row(self, key, text):

        title_label, value_label = self.rows[key]
        value_label.set_text(text)

        for label in (title_label, value_label):
            label.set_visible(bool(text))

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
        size = properties["size"]
        h_quality, _bitrate, h_length, _length = properties["file_attributes"].parse_quality_length(
            size, always_show_bitrate=True
        )
        queue_position = properties.get("queue_position", 0)
        speed = properties.get("speed", 0)
        country_code = properties.get("country_code")
        country_name = core.network_filter.COUNTRIES.get(country_code)

        self._set_row("name", properties["basename"])
        self._set_row("size", _("%(size)s (%(bytes)s bytes)") % {"size": human_size(size), "bytes": humanize(size)})
        self._set_row("quality", h_quality)
        self._set_row("length", h_length)
        self._set_row("folder", properties["virtual_folder_path"])
        self._set_row("path", properties.get("real_folder_path") or "")
        self._set_row("user", properties["user"])
        self._set_row("country", country_name or "")
        self._set_row("speed", human_speed(speed) if speed else "")
        self._set_row("queue", humanize(queue_position) if queue_position else "")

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
