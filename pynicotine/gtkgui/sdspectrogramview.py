# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""View spectrogram: right click on a finished FLAC or MP3 in Downloads, or on a song in Shared folders. Only with
the FLAC Detective add-on, which brings what it needs to read the sound."""

import os
import threading

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine import sdspectrogram
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import SD_DIALOG_MARGIN
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.logfacility import log
from pynicotine.utils import get_decimal_separator
from pynicotine.utils import human_length

ACTION_NAME = "sd-spectrogram"
FREQUENCY_LINES = (5000, 10000, 15000, 20000, 40000)


def install(application):
    """The "app.sd-spectrogram" action of the menus."""

    if application.lookup_action(ACTION_NAME) is not None:
        return

    action = Gio.SimpleAction(name=ACTION_NAME, parameter_type=GLib.VariantType("s"))
    action.connect("activate", lambda _action, value: SpectrogramDialog(application, value.get_string()).present())
    application.add_action(action)


def get_finished_download(selected_transfers):
    """The finished song selected in Downloads whose spectrogram can be shown, or None."""

    if len(selected_transfers) != 1:
        return None

    from pynicotine.core import core  # pylint: disable=import-outside-toplevel
    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    transfer = next(iter(selected_transfers))

    if transfer.status != TransferStatus.FINISHED:
        return None

    file_path = core.downloads.get_current_download_file_path(transfer)
    return file_path if sdspectrogram.can_show(file_path) else None


def _khz(frequency):
    return f"{frequency / 1000:g}".replace(".", get_decimal_separator())


class SpectrogramDialog(Dialog):

    WIDTH = 800
    HEIGHT = 288  # Whole in a screen of 1366x768 at 125 %, with the text below it

    def __init__(self, application, file_path):

        self.file_path = file_path
        self._closed = False

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # In its place from the start: shown later, the dialog was already sized and the text under the picture was cut
        self.details_label = Gtk.Label(label=_("Spectrogram"), xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(self.details_label, "dim-label")
        box.append(self.details_label)

        self.stack = Gtk.Stack(hhomogeneous=True, vhomogeneous=True)
        self.state = StateView(icon_name="sd-music-note-symbolic")
        self.state.show_waiting(_("Reading the song…"))
        self.stack.add_named(self.state.widget, "state")

        self.overlay = Gtk.Overlay(halign=Gtk.Align.CENTER)
        self.picture = Gtk.Picture(can_shrink=False, content_fit=Gtk.ContentFit.FILL)
        self.picture.set_size_request(self.WIDTH, self.HEIGHT)
        add_css_class(self.picture, "sd-spectrogram")
        self.overlay.set_child(self.picture)

        image_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        image_box.append(self.overlay)
        time_row = Gtk.Box()
        self.start_label = Gtk.Label(label=human_length(0), xalign=0, hexpand=True)
        self.end_label = Gtk.Label(xalign=1)

        for label in (self.start_label, self.end_label):
            add_css_class(label, "dim-label")
            time_row.append(label)

        image_box.append(time_row)
        self.stack.add_named(image_box, "image")
        # As tall as the picture and its times: taller, the text below was left apart from them
        self.stack.set_size_request(self.WIDTH, -1)
        box.append(self.stack)

        # A sentence per line, each one within the 60 letters of a text to read
        hint = Gtk.Label(
            label=_("A real FLAC usually reaches 20–22 kHz.\n"
                    "If the colors cut off near 16 kHz, it was probably an MP3."),
            xalign=0, wrap=True)
        add_css_class(hint, "dim-label")
        # An MP3 doesn't claim to be anything else
        hint.set_visible(not file_path.lower().endswith(".mp3"))
        hint_clamp = readable_text(hint)
        hint_clamp.set_margin_top(-4)  # 8 from the times: it explains the picture, it isn't another block
        box.append(hint_clamp)

        # The song on one line, as wide as the picture: a title that wraps takes less than half of this dialog
        content = sd_content_dialog_box(os.path.splitext(os.path.basename(file_path))[0], box, ())
        content.sd_title_label.set_wrap(False)
        content.sd_title_label.set_ellipsize(Pango.EllipsizeMode.END)
        full_text_when_cut(content.sd_title_label)

        # Wider than a ContentDialog: the picture needs the room
        super().__init__(
            application=application,
            content_box=content,
            default_button=content.sd_close_button,
            close_callback=self.on_close,
            title=_("Spectrogram of %s") % os.path.basename(file_path),
            width=self.WIDTH + (2 * SD_DIALOG_MARGIN),
            resizable=False
        )
        sd_content_dialog_finish(self)

        thread = threading.Thread(target=self._compute, name="SpectrogramThread", daemon=True)
        thread.start()

    def on_close(self, *_args):
        self._closed = True

    def _compute(self):

        try:
            result = sdspectrogram.compute(self.file_path, width=self.WIDTH, height=self.HEIGHT)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Can't draw the spectrogram of %s: %s", (self.file_path, error))
            call_from_thread(self._show_error)
            return

        call_from_thread(self._show_result, result)

    def _show_error(self):

        if not self._closed:
            self.state.show_error(
                _("Couldn't read this song"),
                _("The file may be damaged or no longer be there. Try playing it: if it doesn't play either, download "
                  "it again."))

        return False

    def _show_result(self, result):

        if self._closed:
            return False

        texture = Gdk.MemoryTexture.new(
            result.width, result.height, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(result.pixels), result.width * 3)
        self.picture.set_paintable(texture)

        for frequency in FREQUENCY_LINES:
            if frequency >= result.sample_rate / 2:
                break

            row = result.get_row_of_frequency(frequency)
            line = Gtk.Box(valign=Gtk.Align.START, hexpand=True, margin_top=row, height_request=1, can_target=False)
            add_css_class(line, "sd-spectrogram-line")
            label = Gtk.Label(label=_("%s kHz") % _khz(frequency), valign=Gtk.Align.START,
                              halign=Gtk.Align.START, margin_top=max(row - 18, 0), margin_start=6, can_target=False)
            add_css_class(label, "sd-spectrogram-label")
            self.overlay.add_overlay(line)
            self.overlay.add_overlay(label)

        if result.bit_depth:
            # "FLAC 16-bit · 44.1 kHz", as in the lists
            quality = _("%(bits)s-bit · %(rate)s kHz") % {"bits": result.bit_depth, "rate": _khz(result.sample_rate)}
            details = [_("Spectrogram"), f"{result.format_name} {quality}".strip()]
        else:
            details = [_("Spectrogram"), result.format_name, _("%s kHz") % _khz(result.sample_rate)]

        details.append(human_length(result.duration))
        self.details_label.set_label(" · ".join(detail for detail in details if detail))
        self.end_label.set_label(human_length(result.duration))
        self.stack.set_visible_child_name("image")
        return False
