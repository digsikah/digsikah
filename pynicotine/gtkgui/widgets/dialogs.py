# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.sdlayout import use_own_peek_icon
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.combobox import ComboBox
from pynicotine.gtkgui.widgets.sdclamp import make_texts_readable
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdwindowhandle import new_window_handle
from pynicotine.gtkgui.widgets.textview import TextView
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.window import Window


class Dialog(Window):

    def __init__(self, application, content_box=None, buttons_start=(), buttons_end=(),
                 default_button=None, show_callback=None, close_callback=None, title="", width=0, height=0,
                 modal=True, resizable=True, show_title=True, show_title_buttons=True):

        if GTK_API_VERSION >= 4:
            # GTK leaves the size of a window as it is at 125 %, while everything inside grows
            width, height = (round(size * get_ui_scale()) for size in (width, height))

        self.application = application
        self.modal = modal
        self.default_width = width
        self.default_height = height
        self.default_button = default_button
        self.parent = None
        self.escape_accelerator = None

        self.show_callback = show_callback
        self.close_callback = close_callback

        # The part of a ContentDialog that scrolls when the screen is too short for it (small screens, 125 %)
        self.sd_body_scrolled = getattr(content_box, "sd_body_scrolled", None)
        self.sd_body_max_height = None

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, visible=True)
        widget = Gtk.Window(
            destroy_with_parent=True,
            default_width=width,
            default_height=height,
            resizable=resizable,
            child=container
        )
        super().__init__(widget)

        if GTK_API_VERSION == 3:
            if os.environ.get("GDK_BACKEND") == "broadway":
                # Workaround for dialogs being centered at (0,0) coords on startup
                position = Gtk.WindowPosition.CENTER
            else:
                position = Gtk.WindowPosition.CENTER_ON_PARENT

            widget.set_position(position)                    # pylint: disable=no-member
            widget.set_type_hint(Gdk.WindowTypeHint.DIALOG)  # pylint: disable=no-member

        if content_box:
            content_box.set_vexpand(True)
            make_texts_readable(content_box)

            if GTK_API_VERSION >= 4:
                container.append(content_box)  # pylint: disable=no-member
            else:
                container.add(content_box)     # pylint: disable=no-member

        if config.sections["ui"]["header_bar"]:
            self._init_header_bar(buttons_start, buttons_end, show_title, show_title_buttons)
        else:
            self._init_action_area(container, buttons_start, buttons_end)

        if default_button:
            if GTK_API_VERSION >= 4:
                widget.set_default_widget(default_button)  # pylint: disable=no-member
            else:
                default_button.set_can_default(True)       # pylint: disable=no-member
                widget.set_default(default_button)         # pylint: disable=no-member

        self.set_title(title)
        self._set_dialog_properties()

    def _init_header_bar(self, buttons_start=(), buttons_end=(), show_title=True, show_title_buttons=True):

        header_bar = Gtk.HeaderBar()
        self.widget.set_titlebar(header_bar)

        if GTK_API_VERSION >= 4:
            try:
                header_bar.set_use_native_controls(True)             # pylint: disable=no-member

            except AttributeError:
                # Older GTK version
                pass

            header_bar.set_show_title_buttons(show_title_buttons)    # pylint: disable=no-member

            if not show_title:
                header_bar.set_title_widget(Gtk.Box())               # pylint: disable=no-member
                add_css_class(header_bar, "flat")
        else:
            header_bar.set_show_close_button(show_title_buttons)     # pylint: disable=no-member

            if not show_title:
                header_bar.set_custom_title(Gtk.Box(visible=False))  # pylint: disable=no-member

        for button in buttons_start:
            header_bar.pack_start(button)

        for button in reversed(buttons_end):
            header_bar.pack_end(button)

        header_bar.set_visible(True)

    def _init_action_area(self, container, buttons_start=(), buttons_end=()):

        if not buttons_start and not buttons_end:
            return

        action_area = Gtk.Box(visible=True)
        action_area_start = Gtk.Box(homogeneous=True, margin_start=6, margin_end=6, margin_top=6, margin_bottom=6,
                                    spacing=6, visible=True)
        action_area_end = Gtk.Box(halign=Gtk.Align.END, hexpand=True, homogeneous=True,
                                  margin_start=6, margin_end=6, margin_top=6, margin_bottom=6, spacing=6, visible=True)

        add_css_class(action_area, "action-area")

        if GTK_API_VERSION >= 4:
            container.append(action_area)             # pylint: disable=no-member
            action_area.append(action_area_start)     # pylint: disable=no-member
            action_area.append(action_area_end)       # pylint: disable=no-member
        else:
            container.add(action_area)                # pylint: disable=no-member
            action_area.add(action_area_start)        # pylint: disable=no-member
            action_area.add(action_area_end)          # pylint: disable=no-member

        for button in buttons_start:
            # Cancel button is to the left in header bars, but always to the right in action areas.
            # This matches built-in GTK dialogs (color and font choosers).
            action_area = action_area_end if button.get_label() == _("_Cancel") else action_area_start

            if GTK_API_VERSION >= 4:
                action_area.append(button)      # pylint: disable=no-member
            else:
                action_area.add(button)         # pylint: disable=no-member

        for button in buttons_end:
            if GTK_API_VERSION >= 4:
                action_area_end.append(button)        # pylint: disable=no-member
            else:
                action_area_end.add(button)           # pylint: disable=no-member

    def _on_show(self, *_args):

        if self.escape_accelerator is None:
            # Create Escape accelerator here to allow dialogs to override it
            self.escape_accelerator = Accelerator("Escape", self.widget, self.close)

        self.application.add_window(self.widget)

        self._unselect_focus_label()
        self._focus_default_button()

        if self.show_callback is not None:
            self.show_callback(self)

    def _on_close_request(self, *_args):

        if self not in Window.active_dialogs:
            return False

        Window.active_dialogs.remove(self)
        self.application.remove_window(self.widget)

        if self.close_callback is not None:
            self.close_callback(self)

        # Hide the dialog
        self.widget.set_visible(False)

        if sys.platform == "darwin":
            # Detach the dialog from parent to prevent hidden dialogs from appearing when
            # toggling header bar.
            self.widget.set_transient_for(None)

        if sys.platform == "win32":
            # Workaround for parent window minimizing when closing dialog
            # https://gitlab.gnome.org/GNOME/gtk/-/issues/7313
            if self.parent is not None and self.parent.is_visible():
                self.parent.present()

        return True

    def _set_dialog_properties(self):

        if GTK_API_VERSION >= 4:
            self.widget.connect("close-request", self._on_close_request)
        else:
            self.widget.connect("delete-event", self._on_close_request)

        self.widget.connect("show", self._on_show)

    def _resize_dialog(self):

        if self.widget.get_visible():
            return

        self._sd_fit_body()

        dialog_width = self.default_width
        dialog_height = self.default_height

        if not dialog_width and not dialog_height:
            return

        main_window_width = self.parent.get_width()
        main_window_height = self.parent.get_height()

        if main_window_width and dialog_width > main_window_width:
            dialog_width = main_window_width - 30

        if main_window_height and dialog_height > main_window_height:
            dialog_height = main_window_height - 30

        self.widget.set_default_size(dialog_width, dialog_height)

    def _sd_fit_body(self):
        """Small screens (1280×720 or 1366×768, above all at 125 %): a dialog is never taller than the window it
        belongs to. Its title and its band of buttons stay in sight and only the content in between scrolls, as
        a Windows 11 ContentDialog does. With room, nothing changes."""

        scrolled = self.sd_body_scrolled

        if scrolled is None or self.parent is None:
            return

        parent_height = self.parent.get_height()

        if parent_height <= 0:
            return

        if self.sd_body_max_height is None:
            self.sd_body_max_height = scrolled.get_max_content_height()

        scrolled.set_max_content_height(-1)
        container = self.widget.get_child()
        width = self.widget.get_width() or self.default_width or -1
        total_height = container.measure(Gtk.Orientation.VERTICAL, width)[1]
        body_height = scrolled.measure(Gtk.Orientation.VERTICAL, width)[1]
        titlebar = self.widget.get_titlebar()
        titlebar_height = titlebar.measure(Gtk.Orientation.VERTICAL, -1)[1] if titlebar is not None else 0

        # The same 30 px of air as _resize_dialog, and never so short that nothing can be read
        limit = max(parent_height - 30 - titlebar_height - (total_height - body_height), 120)

        if self.sd_body_max_height > 0:
            limit = min(limit, self.sd_body_max_height)

        scrolled.set_max_content_height(limit)

    def _focus_default_button(self):

        if not self.default_button:
            return

        if not self.default_button.get_visible():
            return

        self.default_button.grab_focus()

    def _unselect_focus_label(self):
        """Unselect default focus widget if it's a label."""

        focus_widget = self.widget.get_focus()

        if isinstance(focus_widget, Gtk.Label):
            focus_widget.select_region(start_offset=0, end_offset=0)
            self.widget.set_focus(None)

    def _finish_present(self, present_callback):
        self.widget.set_modal(self.modal and self.parent.is_visible())
        present_callback()

    def set_show_title_buttons(self, visible):

        header_bar = self.widget.get_titlebar()

        if header_bar is None:
            return

        if GTK_API_VERSION >= 4:
            header_bar.set_show_title_buttons(visible)    # pylint: disable=no-member
        else:
            header_bar.set_show_close_button(visible)     # pylint: disable=no-member

    def _is_under(self, dialog):
        """If the other dialog was opened from this one, it can't be its parent too: with two dialogs on top of each
        other, GTK looks for the one on top for ever and the program hangs."""

        window = dialog.widget

        while window is not None:
            if window is self.widget:
                return True

            window = window.get_transient_for()

        return False

    def present(self):

        self.parent = self.application.window

        for active_dialog in reversed(Window.active_dialogs):
            if isinstance(active_dialog, Dialog) and not self._is_under(active_dialog):
                self.parent = active_dialog
                break

        if self.parent is not None:
            if GTK_API_VERSION >= 4 and sys.platform == "darwin" and self.parent.is_fullscreen():
                # Workaround for dialogs incorrectly entering fullscreen and messing up
                # window management
                self.parent.unfullscreen()

            self.widget.set_transient_for(self.parent.widget)

        if self not in Window.active_dialogs:
            Window.active_dialogs.append(self)

        # Shrink the dialog if it's larger than the parent window
        self._resize_dialog()

        # Show dialog after slight delay to work around issue where dialogs don't
        # close if another one is shown right after
        GLib.idle_add(self._finish_present, super().present, priority=GLib.PRIORITY_HIGH_IDLE)


# From the edge of a dialog to what it has inside, as in the cards and the flyouts of the program. The dialogs to read
# (What's New, the licenses) keep the 24 of a ContentDialog, with larger text
SD_DIALOG_MARGIN = 16
SD_READING_DIALOG_MARGIN = 24


def _sd_title_row(title_label):
    """The title of a dialog without buttons, and the × that closes it."""

    close_button = Gtk.Button(icon_name="sd-caption-close-symbolic", tooltip_text=_("Close"),
                              valign=Gtk.Align.START, margin_end=SD_DIALOG_MARGIN - 8, visible=True)
    add_css_class(close_button, "sd-icon-button")
    add_css_class(close_button, "sd-dialog-close")
    close_button.connect("clicked", lambda button: button.get_root().close())

    title_label.set_hexpand(True)
    title_label.set_margin_end(12)
    title_row = Gtk.Box(visible=True)
    title_row.append(title_label)
    title_row.append(close_button)
    return title_row, close_button


def sd_content_dialog_box(title, body, buttons, start_buttons=(), even_buttons=True, icon_name=None,
                          is_reading=False):
    """The content of a dialog like the Windows 11 ContentDialog. Title of 14 px in the dialog, the text, and a
    footer band with the buttons on the right, each as wide as the widest: the main one first (accent), Cancel
    last. start_buttons (such as Back in a step-by-step dialog) go apart, at the left of the band. Three buttons with a
    long text don't fit in the 548 px of a dialog if they are all as wide as the longest: even_buttons=False. After
    creating the Dialog, call sd_content_dialog_finish().

    The body gets the same margins in every dialog: 16 at the sides and 8 under the title (4 are of the title).
    is_reading, a dialog with a long text to read: 24, and a title of 20 (also in sd_content_dialog_finish).

    icon_name is only for a dialog that opens on its own and stands for one thing of the program, such as the star of a
    wish: beside the title, as big as its letters. The rest have none.

    A dialog that only shows something, with nothing to decide, has no buttons: a × beside the title closes it
    (content.sd_close_button, its default_button) and there is no footer."""

    margin = SD_READING_DIALOG_MARGIN if is_reading else SD_DIALOG_MARGIN
    title_label = Gtk.Label(label=title, xalign=0, wrap=True, margin_start=margin, margin_end=margin)
    add_css_class(title_label, "sd-dialog-title")

    body.set_margin_top(8 if is_reading else 4)
    body.set_margin_bottom(0)  # the footer has its own space above
    body.set_margin_start(margin)
    body.set_margin_end(margin)

    # On a short screen only the text scrolls: the title and the buttons stay in sight (Dialog._sd_fit_body)
    scrolled = Gtk.ScrolledWindow(child=body, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                  vexpand=True)

    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    content.sd_title_label = title_label
    content.sd_body_scrolled = scrolled

    if not buttons:
        title_row, content.sd_close_button = _sd_title_row(title_label)
        scrolled.set_margin_bottom(margin)
        content.append(title_row)
        content.append(scrolled)
        return content

    footer = Gtk.Box()
    add_css_class(footer, "dialog-action-box")
    add_css_class(footer, "sd-dialog-footer")

    if start_buttons:
        start_area = Gtk.Box(homogeneous=True)
        add_css_class(start_area, "dialog-action-area")

        for button in start_buttons:
            start_area.append(button)

        footer.append(start_area)

    # The 8 px between buttons come from the CSS, and would add up with a spacing given here
    action_area = Gtk.Box(hexpand=True, halign=Gtk.Align.END, homogeneous=even_buttons)
    add_css_class(action_area, "dialog-action-area")

    for button in buttons:
        action_area.append(button)

    footer.append(action_area)

    if icon_name:
        title_label.set_margin_start(0)
        icon = Gtk.Image(icon_name=icon_name, pixel_size=16, margin_start=margin, margin_bottom=4)  # as the title
        add_css_class(icon, "sd-accent")
        title_row = Gtk.Box(spacing=8)
        title_row.append(icon)
        title_row.append(title_label)
        content.append(title_row)
    else:
        content.append(title_label)

    content.append(scrolled)
    content.append(footer)
    return content


def sd_content_dialog_finish(dialog, is_reading=False):
    """No title bar, only a strip to move the dialog, like the other ContentDialogs."""

    strip = new_window_handle(Gtk.Box(
        height_request=SD_READING_DIALOG_MARGIN if is_reading else SD_DIALOG_MARGIN))
    add_css_class(strip, "sd-dialog-strip")
    dialog.widget.set_titlebar(strip)

    for css_class in ("dialog", "messagedialog", "sd-content-dialog"):
        add_css_class(dialog.widget, css_class)

    if is_reading:
        add_css_class(dialog.widget, "sd-dialog-reading")


class MessageDialog(Window):

    if GTK_API_VERSION == 3:
        class InternalMessageDialog(Gtk.Window):
            __gtype_name__ = "MessageDialog"

            def __init__(self, *args, **kwargs):
                self.set_css_name("messagedialog")
                super().__init__(*args, **kwargs)

    def __init__(self, application, title, message, callback=None, callback_data=None, long_message=None,
                 buttons=None, destructive_response_id=None, selectable=False, button_icons=None):
        """button_icons: {response: icon name}, only for a button that is known by its icon in the rest of the program
        (the star of a wish). The others go without, as in Windows."""

        self.application = application
        self.callback = callback
        self.callback_data = callback_data
        self.destructive_response_id = destructive_response_id
        self.button_icons = button_icons or {}
        self.container = Gtk.Box(hexpand=True, orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self.parent = None
        self.message_label = None
        self.sd_message_clamp = None
        self.default_focus_widget = None
        self.sd_primary_response_id = None
        self.sd_action_area = None
        self.sd_message_area = None

        if not buttons:
            buttons = [("cancel", _("Close"))]

        widget = self._create_dialog(title, message, buttons, selectable)
        super().__init__(widget=widget)

        self._add_long_message(long_message)

    def _create_dialog(self, title, message, buttons, selectable):

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        add_css_class(vbox, "dialog-vbox")

        if GTK_API_VERSION >= 4:
            window_class = Gtk.Window
            window_child = new_window_handle(vbox, visible=True)
        else:
            # Need to subclass Gtk.Window in GTK 3 to set CSS name
            window_class = self.InternalMessageDialog
            window_child = vbox

        widget = window_class(
            destroy_with_parent=True,
            title=title,
            resizable=False,
            child=window_child
        )

        Accelerator("Escape", widget, self.close)

        for css_class in ("dialog", "message", "messagedialog"):
            add_css_class(widget, css_class)

        header_bar = Gtk.Box(height_request=16, visible=True)
        box = Gtk.Box(margin_start=SD_DIALOG_MARGIN, margin_end=SD_DIALOG_MARGIN, visible=True)
        message_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, hexpand=True, visible=True)
        action_box = Gtk.Box(visible=True)
        action_area = Gtk.Box(hexpand=True, homogeneous=True, visible=True)

        title_label = Gtk.Label(
            halign=Gtk.Align.CENTER, label=title, valign=Gtk.Align.START, wrap=True, max_width_chars=60, visible=True
        )
        self.message_label = Gtk.Label(
            margin_bottom=2, halign=Gtk.Align.CENTER, label=message, valign=Gtk.Align.START, vexpand=True, wrap=True,
            max_width_chars=60, selectable=selectable, visible=True
        )

        add_css_class(title_label, "title-2")
        add_css_class(action_box, "dialog-action-box")
        add_css_class(action_area, "dialog-action-area")

        if GTK_API_VERSION >= 4:
            header_bar_handle = new_window_handle(header_bar, visible=True)
            widget.set_titlebar(header_bar_handle)
            widget.connect("close-request", self._on_close_request)

            internal_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)

            vbox.append(internal_vbox)                                # pylint: disable=no-member
            vbox.append(action_box)                                   # pylint: disable=no-member
            internal_vbox.append(box)                                 # pylint: disable=no-member
            box.append(message_area)                                  # pylint: disable=no-member

            message_area.append(title_label)                          # pylint: disable=no-member
            self.sd_message_clamp = readable_text(self.message_label)
            message_area.append(self.sd_message_clamp)  # pylint: disable=no-member
            message_area.append(self.container)                       # pylint: disable=no-member
            self.sd_message_area = message_area

            action_box.append(action_area)                            # pylint: disable=no-member
        else:
            widget.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)  # pylint: disable=no-member
            widget.set_skip_taskbar_hint(True)                        # pylint: disable=no-member
            widget.set_type_hint(Gdk.WindowTypeHint.DIALOG)           # pylint: disable=no-member
            widget.set_titlebar(header_bar)
            widget.connect("delete-event", self._on_close_request)

            vbox.set_spacing(20)
            vbox.add(box)                                             # pylint: disable=no-member
            vbox.add(action_box)                                      # pylint: disable=no-member
            box.add(message_area)                                     # pylint: disable=no-member

            message_area.add(title_label)                             # pylint: disable=no-member
            message_area.add(self.message_label)                      # pylint: disable=no-member
            message_area.add(self.container)                          # pylint: disable=no-member

            action_box.add(action_area)                               # pylint: disable=no-member

        if SOULDIGGER_THEME_ENABLED:
            self.message_label.set_margin_bottom(0)
            message_area.set_spacing(4)  # 8 under the title, as in the others
            self.container.set_margin_top(4)  # 8 from the text to the field
            buttons = self._sd_arrange_content_dialog(widget, title_label, action_box, buttons)

            if GTK_API_VERSION >= 4 and all(response_type == "cancel" for response_type, _label in buttons):
                # Nothing to answer: the × beside the title closes it, with no footer
                message_area.remove(title_label)               # pylint: disable=no-member
                title_label.set_margin_start(SD_DIALOG_MARGIN)
                title_row, close_button = _sd_title_row(title_label)
                internal_vbox.prepend(title_row)               # pylint: disable=no-member
                message_area.set_margin_top(4)
                box.set_margin_bottom(SD_DIALOG_MARGIN)
                vbox.remove(action_box)                        # pylint: disable=no-member
                self.sd_action_area = None
                self.default_focus_widget = close_button
                widget.set_default_widget(close_button)        # pylint: disable=no-member
                return widget

        for response_type, button_label in buttons:
            button = Gtk.Button(use_underline=True, hexpand=True, visible=True)
            button.connect("clicked", self._on_button_pressed, response_type)

            if GTK_API_VERSION >= 4:
                action_area.append(button)  # pylint: disable=no-member
            else:
                action_area.add(button)     # pylint: disable=no-member

            if response_type == self.destructive_response_id:
                add_css_class(button, "destructive-action")

            elif response_type in {"cancel", "ok"}:
                if (SOULDIGGER_THEME_ENABLED and response_type == "cancel"
                        and self.sd_primary_response_id not in {None, self.destructive_response_id}):
                    # No goes last: it mustn't take Enter and the focus from the main answer
                    button.set_label(button_label)
                    continue

                if GTK_API_VERSION >= 4:
                    widget.set_default_widget(button)  # pylint: disable=no-member
                else:
                    button.set_can_default(True)       # pylint: disable=no-member
                    widget.set_default(button)         # pylint: disable=no-member

                if response_type == "ok":
                    add_css_class(button, "suggested-action")

                self.message_label.set_mnemonic_widget(button)
                self.default_focus_widget = button

            if SOULDIGGER_THEME_ENABLED and response_type == self.sd_primary_response_id:
                # Windows 11 (ContentDialog): the main answer is the accent button, first on the left
                add_css_class(button, "suggested-action")
                add_css_class(button, "sd-primary")

                if response_type != self.destructive_response_id:
                    # Windows 11: Enter does the main answer ("Quit"), not "No"
                    if GTK_API_VERSION >= 4:
                        widget.set_default_widget(button)  # pylint: disable=no-member
                    else:
                        button.set_can_default(True)       # pylint: disable=no-member
                        widget.set_default(button)         # pylint: disable=no-member

                    self.default_focus_widget = button

            # Set mnemonic widget before button label in order for screen reader to
            # read both labels
            button.set_label(button_label)

            if SOULDIGGER_THEME_ENABLED and response_type in self.button_icons:
                from pynicotine.gtkgui.sdlayout import with_icon  # pylint: disable=import-outside-toplevel
                with_icon(button, self.button_icons[response_type])
                button.get_child().set_halign(Gtk.Align.CENTER)

        return widget

    def _sd_arrange_content_dialog(self, widget, title_label, action_box, buttons):
        """Dialogs look like the Windows 11 ContentDialog. Title and text aligned to the left, buttons in a footer
        band, the main answer first and in the accent color, cancel last."""

        add_css_class(widget, "sd-content-dialog")
        add_css_class(action_box, "sd-dialog-footer")

        if GTK_API_VERSION >= 4:
            add_css_class(widget.get_titlebar(), "sd-dialog-strip")

        # Buttons on the right, each as wide as the widest, not filling the whole footer 50/50
        action_area = action_box.get_first_child() if GTK_API_VERSION >= 4 else None

        if action_area is not None:
            self.sd_action_area = action_area
            action_area.set_hexpand(True)
            action_area.set_halign(Gtk.Align.END)

        for label in (title_label, self.message_label):
            label.set_halign(Gtk.Align.START)
            label.set_xalign(0)

        title_label.remove_css_class("title-2")
        add_css_class(title_label, "sd-dialog-title")

        cancel_buttons = [button for button in buttons if button[0] in {"cancel", "no"}]
        other_buttons = [button for button in buttons if button[0] not in {"cancel", "no"}]
        self.sd_primary_response_id = other_buttons[0][0] if other_buttons else None

        return other_buttons + cancel_buttons

    def _sd_fit_buttons(self):
        """Three buttons as wide as the longest one can need more room than the text, whose lines stop at 60 letters:
        the dialog grew with them and left an empty strip beside the text. Then each is as wide as its own label."""

        if self.sd_action_area is None or self.sd_message_area is None:
            return

        buttons_width, text_width = (
            area.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for area in (self.sd_action_area, self.sd_message_area))

        if buttons_width > text_width and len(list(self.sd_action_area)) > 2:
            self.sd_action_area.set_homogeneous(False)

    def _add_long_message(self, text):

        if not text:
            return

        box = Gtk.Box(visible=True)
        scrolled_window = Gtk.ScrolledWindow(min_content_height=75, max_content_height=200,
                                             hexpand=True, vexpand=True, propagate_natural_height=True, visible=True)
        frame = Gtk.Frame(child=box, margin_top=6, visible=True)

        if GTK_API_VERSION >= 4:
            box.append(scrolled_window)   # pylint: disable=no-member
            self.container.append(frame)  # pylint: disable=no-member
        else:
            box.add(scrolled_window)      # pylint: disable=no-member
            self.container.add(frame)     # pylint: disable=no-member

        textview = self.default_focus_widget = TextView(scrolled_window, editable=False)
        textview.add_line(text.rstrip("\n"))

        if GTK_API_VERSION >= 4:
            textview.widget.set_cursor_visible(False)

        self.container.set_visible(True)

    def _on_close_request(self, *_args):

        if self in Window.active_dialogs:
            Window.active_dialogs.remove(self)

        self.destroy()

    def _on_button_pressed(self, _button, response_type):

        if self.callback and response_type != "cancel":
            self.callback(self, response_type, self.callback_data)

        # "Run in Background" response already closes all dialogs
        if response_type != "run_background":
            self.close()

    def _finish_present(self, present_callback):
        self.widget.set_modal(self.parent and self.parent.is_visible())
        present_callback()

    def present(self):

        self.parent = self.application.window

        for active_dialog in reversed(Window.active_dialogs):
            if isinstance(active_dialog, Dialog):
                self.parent = active_dialog
                break

        if self.parent is not None:
            if GTK_API_VERSION >= 4 and sys.platform == "darwin" and self.parent.is_fullscreen():
                # Workaround for dialogs incorrectly entering fullscreen and messing up
                # window management
                self.parent.unfullscreen()

            self.widget.set_transient_for(self.parent.widget)

        if self not in Window.active_dialogs:
            Window.active_dialogs.append(self)

        self._sd_fit_buttons()

        if self.default_focus_widget:
            self.default_focus_widget.grab_focus()

        # Show dialog after slight delay to work around issue where dialogs don't
        # close if another one is shown right after
        GLib.idle_add(self._finish_present, super().present, priority=GLib.PRIORITY_HIGH_IDLE)


class OptionDialog(MessageDialog):

    def __init__(self, *args, option_label="", option_value=False, buttons=None, **kwargs):

        if not buttons:
            buttons = [
                ("cancel", _("_No")),
                ("ok", _("_Yes"))
            ]

        super().__init__(*args, buttons=buttons, **kwargs)

        self.toggle = None

        if option_label:
            self.toggle = self.default_focus_widget = self._add_option_toggle(option_label, option_value)

    def _add_option_toggle(self, option_label, option_value):

        toggle = Gtk.CheckButton(label=option_label, active=option_value, receives_default=True, visible=True)

        if option_label:
            if GTK_API_VERSION >= 4:
                self.container.append(toggle)  # pylint: disable=no-member
            else:
                self.container.add(toggle)     # pylint: disable=no-member

        self.container.set_visible(True)
        return toggle

    def get_option_value(self):

        if self.toggle is not None:
            return self.toggle.get_active()

        return None


class EntryDialog(OptionDialog):

    ENTRY_WIDTH = 288  # As the fields of New Wish

    def __init__(self, *args, default="", use_second_entry=False, entry_editable=True, second_entry_editable=True,
                 second_default="", action_button_label=_("_OK"), droplist=None, second_droplist=None,
                 visibility=True, second_visibility=True, max_length=0, second_max_length=0,
                 multiline=False, show_emoji_icon=False, placeholder="", can_be_empty=False, **kwargs):
        """can_be_empty: leaving nothing written is an answer too, such as removing a note. Otherwise there's nothing to
        do until something is written, and the main button waits, as in New Wish."""

        super().__init__(*args, buttons=[
            ("cancel", _("_Cancel")),
            ("ok", action_button_label)
        ], **kwargs)

        self.entry_container = None
        self.entry_combobox = None
        self.second_entry_combobox = None

        self.entry_combobox = self.default_focus_widget = self._add_entry_combobox(
            default, has_entry=entry_editable, visibility=visibility,
            max_length=max_length, multiline=multiline, show_emoji_icon=show_emoji_icon, droplist=droplist
        )

        if placeholder:
            self.entry_combobox.set_placeholder_text(placeholder)

        if use_second_entry:
            self.second_entry_combobox = self._add_entry_combobox(
                second_default, has_entry=second_entry_editable,
                visibility=second_visibility, max_length=second_max_length, show_emoji_icon=show_emoji_icon,
                multiline=multiline, droplist=second_droplist
            )

        if SOULDIGGER_THEME_ENABLED and GTK_API_VERSION >= 4:
            self._sd_arrange_field(can_be_empty or multiline)

    def _sd_arrange_field(self, can_be_empty):

        # What the text says is the label of the field: as wide as the field, so that it doesn't make the dialog wider
        self.sd_message_clamp.maximum_callback = None
        self.sd_message_clamp.maximum = self.ENTRY_WIDTH
        message = self.message_label.get_label()

        if "\n\n" not in message:  # with an error above, all of it stays as text
            self.message_label.set_label(message.removesuffix(":").rstrip())
            add_css_class(self.message_label, "sd-dialog-label")

        if can_be_empty:
            return

        button = self.widget.get_default_widget()
        entry = getattr(self.entry_combobox, "entry", None) or self.entry_combobox

        def on_changed(*_args):
            button.set_sensitive(bool(entry.get_text().strip()))

        entry.connect("notify::text", on_changed)
        on_changed()

    def _add_combobox(self, items, has_entry=True, max_length=0, visibility=True):

        combobox = ComboBox(container=self.entry_container, has_entry=has_entry, items=items)

        if has_entry:
            entry = combobox.entry
            entry.set_activates_default(True)
            entry.set_max_length(max_length)
            entry.set_visibility(visibility)

        if self.entry_combobox is None:
            self.message_label.set_mnemonic_widget(entry if has_entry else combobox.widget)

        self.container.set_visible(True)
        return combobox

    def _add_entry(self, visibility=True, max_length=0, multiline=False, show_emoji_icon=False):

        if GTK_API_VERSION >= 4 and not visibility:
            entry = child = mnemonic_widget = Gtk.PasswordEntry(
                activates_default=True, show_peek_icon=True, visible=True
            )
            text_widget = next(iter(entry))
            text_widget.set_truncate_multiline(True)
            use_own_peek_icon(entry)

        elif multiline:
            box = Gtk.Box(visible=True)
            child = Gtk.Frame(child=box, visible=True)
            scrolled_window = Gtk.ScrolledWindow(hexpand=True, height_request=100, visible=True)

            if GTK_API_VERSION >= 4:
                box.append(scrolled_window)  # pylint: disable=no-member
            else:
                box.add(scrolled_window)     # pylint: disable=no-member

            entry = TextView(scrolled_window)
            mnemonic_widget = entry.widget

            Accelerator("Return", entry.widget, self.on_activate_default_accelerator)

        else:
            entry = child = mnemonic_widget = Gtk.Entry(
                activates_default=True, visibility=visibility, show_emoji_icon=show_emoji_icon,
                truncate_multiline=(not visibility), max_length=max_length, visible=True)

            if show_emoji_icon:
                entry.props.secondary_icon_name = "sd-emoji-symbolic"

        if GTK_API_VERSION >= 4:
            self.entry_container.append(child)  # pylint: disable=no-member
        else:
            self.entry_container.add(child)     # pylint: disable=no-member

        if self.entry_combobox is None:
            self.message_label.set_mnemonic_widget(mnemonic_widget)

        self.container.set_visible(True)
        return entry

    def _add_entry_combobox(self, default, has_entry=True, visibility=True,
                            max_length=0, multiline=False, show_emoji_icon=False, droplist=None):

        if self.entry_container is None:
            # As wide as what goes in them, not as the dialog, which can have a longer message or buttons
            self.entry_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.START,
                                           width_request=self.ENTRY_WIDTH, visible=True)

            if GTK_API_VERSION >= 4:
                self.container.prepend(self.entry_container)                    # pylint: disable=no-member
            else:
                self.container.add(self.entry_container)                        # pylint: disable=no-member
                self.container.reorder_child(self.entry_container, position=0)  # pylint: disable=no-member

        if not has_entry or droplist:
            entry_combobox = self._add_combobox(
                droplist, has_entry=has_entry, max_length=max_length, visibility=visibility)
        else:
            entry_combobox = self._add_entry(
                visibility=visibility, max_length=max_length, multiline=multiline, show_emoji_icon=show_emoji_icon)

        entry_combobox.set_text(default)

        return entry_combobox

    def get_entry_value(self):
        return self.entry_combobox.get_text()

    def get_second_entry_value(self):

        if self.second_entry_combobox is None:
            return None

        return self.second_entry_combobox.get_text()

    def on_activate_default_accelerator(self, *_args):
        """Enter - activate default widget."""

        widget = self.widget.get_default_widget()
        widget.activate()
        return True
