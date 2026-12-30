# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings › Downloads › Clean up the names of what you download: the name of the folder and of the file, each with
its card. The usual formats are in a list, with an example of each; your own is written in a dialog."""

from gi.repository import Gtk

from pynicotine import sdrename
from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import SD_DIALOG_MARGIN
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdclamp import FIELD_WIDTH
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import label_control
from pynicotine.gtkgui.widgets.theme import add_css_class

SAMPLE_FOLDER = "[FLAC] stereolab__dots_and_loops (1997) www.musicz.ru"
SAMPLE_FILE = "03_stereolab-brakhage-dj_kraut.flac"
SAMPLE_USER = "dj_kraut"
SAMPLE_TAGS = {
    "artist": "Stereolab", "album": "Dots and Loops", "year": "1997", "track": "03", "title": "Brakhage",
    "format": "FLAC", "genre": "Post-rock", "user": SAMPLE_USER
}


def get_example(is_folder, pattern):
    """What the sample ends up being called."""

    if is_folder:
        return "\\".join(
            sdrename.get_folder_parts(SAMPLE_FOLDER, SAMPLE_TAGS, SAMPLE_USER, pattern) or [SAMPLE_FOLDER])

    return sdrename.get_file_name(SAMPLE_FILE, SAMPLE_TAGS, SAMPLE_USER, pattern) or SAMPLE_FILE


class NameFormat:
    """The control of the card of a name. on_change(pattern) saves it; example_label is the text under the title."""

    def __init__(self, application, key, title, example_label, on_change):

        self.application = application
        self.key = key
        self.title = title
        self.is_folder = key == "rename_folder_pattern"
        self.formats = sdrename.FOLDER_FORMATS if self.is_folder else sdrename.FILE_FORMATS
        self.example_label = example_label
        self.on_change = on_change
        self.is_updating = False

        self.widget = Gtk.Box(spacing=8)
        self.edit_button = Gtk.Button(label=_("Edit…"))
        self.edit_button.connect("clicked", self.on_edit)
        self.dropdown = create_dropdown(
            [sdrename.to_words(pattern) for pattern in self.formats] + [_("Custom format")],
            get_details=lambda: [get_example(self.is_folder, pattern) for pattern in self.formats] + [""])
        self.dropdown.connect("notify::selected", self.on_selected)
        self.widget.append(self.edit_button)
        self.widget.append(self.dropdown)
        self.update()

    def update(self, *_args):

        pattern = config.sections["souldigger"][self.key]
        is_custom = pattern not in self.formats
        self.is_updating = True
        self.dropdown.set_selected(len(self.formats) if is_custom else self.formats.index(pattern))
        self.is_updating = False
        self.edit_button.set_visible(is_custom)
        self.example_label.set_label(_("For example, %s") % get_example(self.is_folder, pattern))

    def on_selected(self, dropdown, _param):

        if self.is_updating:
            return

        if dropdown.get_selected() < len(self.formats):
            self.on_save(self.formats[dropdown.get_selected()])
            return

        self.on_edit()

    def on_edit(self, *_args):
        # Closed without saving, the list goes back to the format there was
        NameFormatDialog(self.application, self.title, self.is_folder, config.sections["souldigger"][self.key],
                         self.on_save, close_callback=self.update).present()

    def on_save(self, pattern):
        self.on_change(pattern)
        self.update()


class NameFormatDialog(Dialog):

    def __init__(self, application, title, is_folder, pattern, callback, close_callback=None):

        self.is_folder = is_folder
        self.callback = callback
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, width_request=FIELD_WIDTH)

        self.entry = Gtk.Entry(text=sdrename.to_display(pattern), activates_default=True)
        self.entry.connect("changed", self.on_changed)
        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        field.append(self.entry)

        if is_folder:
            hint = Gtk.Label(label=_("Use \\ to put a folder inside another one."), xalign=0, wrap=True)
            add_css_class(hint, "sd-dialog-label")
            field.append(hint)

        label_control(self.entry, self.add_block(_("How the name is made"), field))

        # A track and a title belong to one song: they would give each its own folder. Typed, they work too
        tokens = [token for token in sdrename.TOKENS if not is_folder or token not in {"track", "title"}]
        num_columns = 3 if is_folder else 4
        # Columns of the same width: in a line that wraps, the buttons of the second row wouldn't be under the first's
        grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        add_css_class(grid, "sd-button-grid")
        self.token_buttons = {}

        for index, token in enumerate(tokens):
            button = Gtk.Button(label=sdrename.to_words("{" + token + "}"), hexpand=True)
            button.connect("clicked", self.on_add_token, token)
            grid.attach(button, index % num_columns, index // num_columns, 1, 1)
            self.token_buttons[token] = button

        self.add_block(_("Add"), grid)
        self.example_label = Gtk.Label(xalign=0, wrap=True)
        self.add_block(_("It will look like this"), self.example_label)
        self.on_changed()

        save_button = Gtk.Button(label=_("Save"))
        add_css_class(save_button, "suggested-action")
        save_button.connect("clicked", self.on_save)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(title, self.body, (save_button, cancel_button)),
            default_button=save_button,
            show_callback=self.on_show,
            close_callback=close_callback,
            title=title,
            width=FIELD_WIDTH + (2 * SD_DIALOG_MARGIN),
            resizable=False
        )
        sd_content_dialog_finish(self)

    def add_block(self, text, widget):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        label = Gtk.Label(label=text, xalign=0)
        add_css_class(label, "sd-dialog-label")
        box.append(label)
        box.append(widget)
        self.body.append(box)
        return label

    def get_pattern(self):
        """An empty field means the format there is from the start."""

        return (sdrename.from_display(self.entry.get_text()).strip()
                or (sdrename.DEFAULT_FOLDER_PATTERN if self.is_folder else sdrename.DEFAULT_FILE_PATTERN))

    def on_show(self, *_args):
        # At the end, with nothing selected: what you add goes after what there is
        self.entry.grab_focus_without_selecting()
        self.entry.set_position(-1)

    def on_changed(self, *_args):
        self.example_label.set_text(get_example(self.is_folder, self.get_pattern()))

    def on_add_token(self, _button, token):

        text = sdrename.to_display("{" + token + "}")
        position = self.entry.get_position()
        self.entry.insert_text(text, position)
        self.entry.grab_focus_without_selecting()
        self.entry.set_position(position + len(text))

    def on_save(self, *_args):
        pattern = self.get_pattern()
        self.close()
        self.callback(pattern)
