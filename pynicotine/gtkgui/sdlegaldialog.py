# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The license and the licenses of others, inside the program.

Read the license shows the GPL without Internet. Third-party licenses lists the work of other people that travels
with Digsikah, each with its license, and the full list of the libraries of the Windows version."""

import re

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine import sdlegal
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import open_file_path
from pynicotine.utils import open_uri

BODY_HEIGHT = 480
TITLE_PATTERN = re.compile(r" {1,2}\d+\. .{3,70}\.$")


def _label(text, css_class=None, **kwargs):

    label = Gtk.Label(label=text, xalign=0, wrap=True, selectable=True, **kwargs)

    if css_class:
        add_css_class(label, css_class)

    return label


def _read_lines(text):
    """The paragraphs of a license in one piece, so that they fill the width of the dialog, and which ones are titles.
    The files come cut at about 75 letters, and cut again by a narrower dialog they left loose words. A short line was
    cut on purpose. The files have no format: a title is centered with spaces, or is a short line with a number."""

    lines = []
    is_open = False

    for line in text.splitlines():
        is_title = line.startswith(" " * 10) or TITLE_PATTERN.match(line) is not None

        if is_open and line and not line[0].isspace():
            lines[-1][0] += " " + line
        elif is_title or not line.startswith("   "):
            lines.append([line.strip(), is_title])
        else:
            # The points of a list keep their place
            lines.append([line, False])

        is_open = len(line) > 50 and not is_title

    return lines


class LicenseTextDialog(Dialog):
    """The whole text of a license, to read and select."""

    def __init__(self, application, license_id="GPL-3.0-or-later", title=None):

        text = sdlegal.read_license(license_id)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_start=24,
                      margin_end=24)
        buttons = []

        if text is None:
            # The file isn't there (it should be): the web page, as before
            box.append(_label(_("The text of the license isn't on this computer. You can read it on the web.")))
            web_button = Gtk.Button(label=_("Open in the browser"))
            add_css_class(web_button, "suggested-action")
            web_button.connect("clicked", lambda *_args: open_uri(sdlegal.LICENSE_URL))
            buttons.append(web_button)
        else:
            view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
            add_css_class(view, "sd-report-text")
            text_buffer = view.get_buffer()
            title_tag = text_buffer.create_tag(weight=Pango.Weight.SEMIBOLD)

            for line, is_title in _read_lines(text):
                text_buffer.insert_with_tags(
                    text_buffer.get_end_iter(), line + "\n", *((title_tag,) if is_title else ()))

            box.append(view)

        close_button = Gtk.Button(label=_("Close"))
        close_button.connect("clicked", lambda *_args: self.close())
        buttons.append(close_button)
        title = title or _("License")
        content = sd_content_dialog_box(title, box, buttons)
        content.sd_body_scrolled.set_max_content_height(BODY_HEIGHT)

        super().__init__(
            application=application,
            content_box=content,
            default_button=close_button,
            title=title,
            width=540,
            resizable=False
        )
        sd_content_dialog_finish(self)


class ThirdPartyDialog(Dialog):
    """Each piece of work by others that Digsikah carries, and the list of the Windows libraries."""

    def __init__(self, application):

        self.application_ref = application
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=8, margin_start=24,
                      margin_end=24)
        box.append(_label(_("Digsikah carries work made by other people, each under its own free license. "
                            "Thank you to all of them."), "dim-label"))

        for name, purpose, license_id, copyright_text, url in sdlegal.get_third_party():
            box.append(self._create_card(name, purpose, license_id, copyright_text, url))

        notices_path = sdlegal.get_third_party_notices_path()
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(card, "sd-wizard-note")
        card.append(_label(_("Libraries of the Windows version"), "sd-wizard-field-title"))
        card.append(_label(_("GTK, libadwaita, GLib, Pango and PyGObject (LGPL 2.1 or later), Python (PSF), and "
                             "others. The full list, with each version, its license and where to get its source "
                             "code, is in the “licenses” folder next to Digsikah."), "dim-label"))

        if notices_path is not None:
            open_button = Gtk.Button(label=_("Open the list"), halign=Gtk.Align.START)
            open_button.connect("clicked", lambda *_args: open_file_path(notices_path))
            card.append(open_button)

        box.append(card)

        close_button = Gtk.Button(label=_("Close"))
        close_button.connect("clicked", lambda *_args: self.close())
        content = sd_content_dialog_box(_("Third-party licenses"), box, (close_button,))
        content.sd_body_scrolled.set_max_content_height(BODY_HEIGHT)

        super().__init__(
            application=application,
            content_box=content,
            default_button=close_button,
            title=_("Third-party licenses"),
            width=540,
            resizable=False
        )
        sd_content_dialog_finish(self)

    def _create_card(self, name, purpose, license_id, copyright_text, url):

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(card, "sd-wizard-note")
        card.append(_label(name, "sd-wizard-field-title"))
        card.append(_label(purpose, "dim-label"))
        card.append(_label(f"{copyright_text} · {sdlegal.LICENSE_NAMES.get(license_id, license_id)}", "dim-label"))

        buttons = Gtk.Box(spacing=8, margin_top=4)
        license_button = Gtk.Button(label=_("Read the license"))
        license_button.connect(
            "clicked", lambda *_args: LicenseTextDialog(self.application_ref, license_id, title=name).present())
        web_button = Gtk.Button(label=_("Website"))
        web_button.connect("clicked", lambda *_args: open_uri(url))
        buttons.append(license_button)
        buttons.append(web_button)
        card.append(buttons)
        return card
