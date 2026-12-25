# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gtk

from pynicotine.gtkgui.widgets import sdtheme
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import SD_DIALOG_MARGIN
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdcolorpicker import ColorPicker
from pynicotine.gtkgui.widgets.theme import add_css_class


class AccentPreview:
    """How the color will look, in light and in dark mode: it's made darker or lighter until it can be read, so it isn't
    always the one picked."""

    def __init__(self):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        caption = Gtk.Label(label=_("How it will look"), xalign=0)
        add_css_class(caption, "sd-dialog-label")
        self.widget.append(caption)

        tiles = Gtk.Box(spacing=8, homogeneous=True)

        for mode, title in (("light", _("Light")), ("dark", _("Dark"))):
            tile = Gtk.Box(spacing=12, can_target=False)
            add_css_class(tile, "sd-accent-preview")
            add_css_class(tile, f"sd-accent-preview-{mode}")
            text = Gtk.Label(label=title, xalign=0, hexpand=True)
            add_css_class(text, "sd-accent-preview-text")
            tile.append(text)
            sample = Gtk.Label(label=_("Button"))
            add_css_class(sample, "sd-accent-preview-button")
            tile.append(sample)
            tiles.append(tile)

        self.widget.append(tiles)

    @staticmethod
    def get_css(color_hex):

        css = ""

        for mode, on_accent in (("light", sdtheme.LIGHT_ON_ACCENT), ("dark", sdtheme.DARK_ON_ACCENT)):
            accent = sdtheme.adjust_accent(color_hex, dark=(mode == "dark"))
            css += (f".sd-accent-preview-{mode} .sd-accent-preview-text {{ color: {accent}; }} "
                    f".sd-accent-preview-{mode} .sd-accent-preview-button "
                    f"{{ background-color: {accent}; color: {on_accent}; }} ")

        return css


class ColorDialog(Dialog):
    """The accent color, any of them."""

    def __init__(self, application, title, color_hex, callback):

        self.callback = callback
        self.provider = Gtk.CssProvider()

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.picker = ColorPicker(color_hex, self.on_color_changed)
        body.append(self.picker.widget)
        self.preview = AccentPreview()
        body.append(self.preview.widget)

        display = body.get_display()
        Gtk.StyleContext.add_provider_for_display(  # pylint: disable=no-member
            display, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)

        use_button = Gtk.Button(label=_("Use this color"))
        add_css_class(use_button, "suggested-action")
        use_button.connect("clicked", self.on_use)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(title, body, (use_button, cancel_button), even_buttons=False),
            default_button=use_button,
            close_callback=self.on_close,
            title=title,
            width=ColorPicker.WIDTH + (2 * SD_DIALOG_MARGIN),
            resizable=False
        )
        sd_content_dialog_finish(self)

    def on_color_changed(self, color_hex):
        self.provider.load_from_string(AccentPreview.get_css(color_hex))

    def on_use(self, *_args):
        color_hex = self.picker.color_hex
        self.close()
        self.callback(color_hex)

    def on_close(self, *_args):
        self.picker.destroy()
        Gtk.StyleContext.remove_provider_for_display(  # pylint: disable=no-member
            self.preview.widget.get_display(), self.provider)
