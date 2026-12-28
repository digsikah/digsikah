# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings › Transfers › Clean up the names of what you download: the folder and file patterns, buttons to add each
tag, Restore, and a preview before and after."""

from gi.repository import Gtk

from pynicotine import sdrename
from pynicotine.config import config
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sdclamp import form_field
from pynicotine.gtkgui.widgets.sdkeyboard import FlowRow
from pynicotine.gtkgui.widgets.theme import add_css_class

SAMPLE_FOLDER = "[FLAC] stereolab__dots_and_loops (1997) www.musicz.ru"
SAMPLE_FILE = "03_stereolab-brakhage-dj_kraut.flac"
SAMPLE_USER = "dj_kraut"
SAMPLE_TAGS = {
    "artist": "Stereolab", "album": "Dots and Loops", "year": "1997", "track": "03", "title": "Brakhage",
    "format": "FLAC", "genre": "Post-rock", "user": SAMPLE_USER
}


def _small_label(text, css_class="sd-t2", **kwargs):

    label = Gtk.Label(label=text, xalign=0, **kwargs)
    add_css_class(label, css_class)
    add_css_class(label, "sd-small")
    return label


class RenamePatterns:
    """The patterns and the tag buttons. The preview is a widget of its own, below the "no tags" switch."""

    def __init__(self):

        self.last_entry = None
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=48, margin_end=16,
                              margin_top=16, margin_bottom=8)
        self.entries = {}

        for key, label, accessible_name, has_restore in (
            ("rename_folder_pattern", _("Folder"), _("Folder name pattern"), False),
            ("rename_file_pattern", _("File"), _("File name pattern"), True)
        ):
            row = Gtk.Box(spacing=8)
            title = Gtk.Label(label=label, xalign=0, width_chars=8)
            entry = Gtk.Entry(text=sdrename.to_display(config.sections["souldigger"][key]), hexpand=True)
            entry.update_property([Gtk.AccessibleProperty.LABEL], [accessible_name])
            entry.connect("changed", self.on_pattern_changed, key)
            focus = Gtk.EventControllerFocus()
            focus.connect("enter", self.on_entry_focused, entry)
            entry.add_controller(focus)
            row.append(title)
            row.append(form_field(entry))

            if has_restore:
                restore = Gtk.Button(label=_("Restore"))
                restore.connect("clicked", self.on_restore)
                row.append(restore)

            self.entries[key] = entry
            self.widget.append(row)

        tokens = FlowRow(column_spacing=4, row_spacing=4,
                         max_children_per_line=12, halign=Gtk.Align.START)
        tokens.append(_small_label(_("Add:")))
        names = sdrename.token_names()

        for token in sdrename.TOKENS:
            button = Gtk.Button(label="{" + names[token] + "}")
            add_css_class(button, "sd-small")
            button.connect("clicked", self.on_add_token, token)
            tokens.append(button)

        self.widget.append(tokens)
        self.last_entry = self.entries["rename_file_pattern"]
        self.preview = RenamePreview()

    def on_entry_focused(self, _controller, entry):
        self.last_entry = entry

    def on_add_token(self, _button, token):

        entry = self.last_entry
        position = entry.get_position()
        text = "{" + sdrename.token_names()[token] + "}"
        entry.insert_text(text, position)
        entry.set_position(position + len(text))
        entry.grab_focus()

    def on_pattern_changed(self, entry, key):

        pattern = sdrename.from_display(entry.get_text()).strip()
        default = config.defaults["souldigger"][key]
        config.sections["souldigger"][key] = pattern or default
        config.write_configuration()
        self.preview.update()

    def on_restore(self, *_args):

        for key, entry in self.entries.items():
            entry.set_text(sdrename.to_display(config.defaults["souldigger"][key]))


class RenamePreview:

    def __init__(self):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=48, margin_end=16,
                              margin_top=8, margin_bottom=16)
        title = Gtk.Label(label=_("Preview"), xalign=0)
        add_css_class(title, "sd-settings-row-title")
        self.widget.append(title)

        grid = Gtk.Grid(column_spacing=12, row_spacing=2)
        add_css_class(grid, "sd-rename-preview")
        grid.attach(_small_label(_("Before")), 0, 0, 1, 1)
        grid.attach(_small_label(SAMPLE_FOLDER + "\\", "sd-t0", wrap=True, hexpand=True), 1, 0, 1, 1)
        grid.attach(_small_label(SAMPLE_FILE, "sd-t0", wrap=True), 1, 1, 1, 1)
        grid.attach(_small_label(_("After")), 0, 2, 1, 1)
        self.after_folder = _small_label("", "sd-t0", wrap=True, hexpand=True, margin_top=6)
        self.after_folder.set_margin_top(0)
        self.after_file = _small_label("", "sd-t0", wrap=True)
        grid.attach(self.after_folder, 1, 2, 1, 1)
        grid.attach(self.after_file, 1, 3, 1, 1)
        self.widget.append(grid)

        self.widget.append(card_text(_small_label(
            _("Only the names change, never the tags. Characters Windows doesn't accept are replaced."), wrap=True)))
        self.update()

    def update(self, *_args):

        folder_parts = sdrename.get_folder_parts(SAMPLE_FOLDER, SAMPLE_TAGS, SAMPLE_USER) or [SAMPLE_FOLDER]
        file_name = sdrename.get_file_name(SAMPLE_FILE, SAMPLE_TAGS, SAMPLE_USER) or SAMPLE_FILE
        self.after_folder.set_text("\\".join(folder_parts) + "\\")
        self.after_file.set_text(file_name)
