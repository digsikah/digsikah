# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger: the license and the licenses of others, inside the program (D-267, D-573).

«Read the license» shows the GPL without Internet. «Third-party licenses» lists the work of other people that
travels with Souldigger, each with its license, and the full list of the libraries of the Windows version."""

from gi.repository import Gtk

from pynicotine import sdlegal
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import open_file_path
from pynicotine.utils import open_uri


def _label(text, css_class=None, **kwargs):

    label = Gtk.Label(label=text, xalign=0, wrap=True, selectable=True, **kwargs)

    if css_class:
        add_css_class(label, css_class)

    return label


class LicenseTextDialog(Dialog):
    """The whole text of a license, to read and select."""

    def __init__(self, application, license_id="GPL-3.0-or-later", title=None):

        text = sdlegal.read_license(license_id)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=16,
                      margin_start=24, margin_end=24)
        buttons_end = []

        if text is None:
            # The file isn't there (it should be): the web page, as before
            box.append(_label(_("The text of the license isn't on this computer. You can read it on the web.")))
            web_button = Gtk.Button(label=_("Open in the browser"))
            add_css_class(web_button, "suggested-action")
            web_button.connect("clicked", lambda *_args: open_uri(sdlegal.LICENSE_URL))
            buttons_end.append(web_button)
        else:
            view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=8, bottom_margin=8, left_margin=8,
                                right_margin=8)
            add_css_class(view, "sd-report-text")
            view.get_buffer().set_text(text)
            scrolled = Gtk.ScrolledWindow(child=view, vexpand=True, min_content_height=360,
                                          hscrollbar_policy=Gtk.PolicyType.NEVER)
            box.append(scrolled)

        close_button = Gtk.Button(label=_("Close"))
        close_button.connect("clicked", lambda *_args: self.close())
        buttons_end.append(close_button)

        super().__init__(
            application=application,
            content_box=box,
            buttons_end=tuple(buttons_end),
            default_button=close_button,
            title=title or _("License"),
            width=720,
            height=560
        )


class ThirdPartyDialog(Dialog):
    """Each piece of work by others that Souldigger carries, and the list of the Windows libraries."""

    def __init__(self, application):

        self.application_ref = application
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=8, margin_bottom=16,
                      margin_start=24, margin_end=24)
        box.append(_label(_("Souldigger carries work made by other people, each under its own free license. "
                            "Thank you to all of them."), "dim-label"))

        for name, purpose, license_id, copyright_text, url in sdlegal.get_third_party():
            box.append(self._create_card(name, purpose, license_id, copyright_text, url))

        notices_path = sdlegal.get_third_party_notices_path()
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(card, "sd-wizard-note")
        card.append(_label(_("Libraries of the Windows version"), "sd-wizard-field-title"))
        card.append(_label(_("GTK, libadwaita, GLib, Pango and PyGObject (LGPL 2.1 or later), Python (PSF), and "
                             "others. The full list, with each version, its license and where to get its source "
                             "code, is in the “licenses” folder next to Souldigger."), "dim-label"))

        if notices_path is not None:
            open_button = Gtk.Button(label=_("Open the list"), halign=Gtk.Align.START)
            open_button.connect("clicked", lambda *_args: open_file_path(notices_path))
            card.append(open_button)

        box.append(card)

        scrolled = Gtk.ScrolledWindow(child=box, vexpand=True, min_content_height=420,
                                      hscrollbar_policy=Gtk.PolicyType.NEVER)
        close_button = Gtk.Button(label=_("Close"))
        close_button.connect("clicked", lambda *_args: self.close())

        super().__init__(
            application=application,
            content_box=scrolled,
            buttons_end=(close_button,),
            default_button=close_button,
            title=_("Third-party licenses"),
            width=640,
            height=560
        )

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
