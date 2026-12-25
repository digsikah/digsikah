# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Ban dialog.

Choose what to block (messages, downloads or both), for how long, and a note that only you see. Optionally, the IP
address too."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdclamp import form_field
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddialogrows import dialog_row_icon
from pynicotine.gtkgui.widgets.sddialogrows import DialogRow
from pynicotine.gtkgui.widgets.sddialogrows import DialogRows
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdselector import SelectorBar

DAY = 24 * 60 * 60
DURATIONS = (
    (DAY, _("1 day")),
    (7 * DAY, _("7 days")),
    (30 * DAY, _("30 days")),
    (None, _("Forever"))
)
DEFAULT_DURATION = 30 * DAY


def _label(text, css_classes=(), wrap=False):

    label = Gtk.Label(label=text, xalign=0, wrap=wrap)

    if wrap:
        tie_label_words(label)

    for css_class in css_classes:
        label.add_css_class(css_class)

    return label


class BanDialog(Dialog):

    def __init__(self, application, username):

        self.username = username
        self.switches = {}
        self.duration_buttons = {}

        database = core.souldigger.db if core.souldigger is not None else None
        ban = database.get_ban(username) if database is not None and database.is_open else None

        dialog_title = _("Ban %(user)s") % {"user": username}
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.append(readable_text(_label(
            _("Choose what you want to block."), wrap=True)))

        # What to block
        options = DialogRows()

        for key, icon_name, title, description, active in (
            ("hide_messages", "sd-fl-mail-symbolic", _("I don't want to see their messages"),
             _("Not in rooms or in private messages. On Soulseek, this is called “ignoring”."),
             bool(ban["hide_messages"]) if ban is not None else True),
            ("block_downloads", "sd-arrow-download-symbolic", _("They can't download anything from me"),
             _("They won't see your folders in search results or in Browse either."),
             bool(ban["block_downloads"]) if ban is not None else True),
            ("ban_ip", "sd-globe-symbolic", _("Also ban their IP address"),
             _("So they can't get around it by creating a new account. Careful: it can also affect anyone who shares "
               "their connection."),
             ban is not None and ban["ip_address"] is not None)
        ):
            switch = Gtk.Switch(active=active)
            switch.connect("notify::active", self.on_switch_changed)
            self.switches[key] = switch
            options.append(DialogRow(
                dialog_row_icon(icon_name), switch, title=title,
                text_widget=readable_text(_label(description, css_classes=("dim-label", "sd-small"), wrap=True))))

        options_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        options_box.append(options.widget)
        options_box.append(options.create_line())
        content.append(options_box)

        # For how long
        duration_field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        duration_field.append(_label(_("For how long"), css_classes=("heading",)))
        duration_box = SelectorBar(halign=Gtk.Align.START)
        duration_box.add_css_class("sd-segmented")
        selected_duration = DEFAULT_DURATION

        if ban is not None and ban["expires_at"] is None:
            selected_duration = None

        group_button = None

        for duration, duration_label in DURATIONS:
            button = Gtk.ToggleButton(label=duration_label, group=group_button, active=(duration == selected_duration))
            button.add_css_class("sd-view-tab")
            duration_box.append(button)
            self.duration_buttons[duration] = button
            group_button = group_button or button

        duration_field.append(duration_box)
        content.append(duration_field)

        # Note
        note_field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        note_title = Gtk.Box(spacing=8)
        note_title.append(_label(_("Note"), css_classes=("heading",)))
        note_title.append(_label(_("only you can see it"), css_classes=("dim-label",)))
        note_field.append(note_title)
        self.note_entry = Gtk.Entry(
            placeholder_text=_("For example: “shares nothing”"),
            max_length=200, text=(ban["note"] or "") if ban is not None else "")
        self.note_entry.update_property([Gtk.AccessibleProperty.LABEL], [_("Note")])
        note_field.append(form_field(self.note_entry))
        note_field.append(readable_text(_label(
            _("You can undo it whenever you want in Social › Users, in the ··· menu (“Banned users…”)."),
            css_classes=("dim-label", "sd-small"), wrap=True)))
        content.append(note_field)

        # Buttons
        self.ban_button = Gtk.Button(label=_("Ban"))
        self.ban_button.add_css_class("suggested-action")
        self.ban_button.connect("clicked", self.on_ban)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", self.on_cancel)

        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(dialog_title, content, (self.ban_button, cancel_button)),
            default_button=self.ban_button,
            title=dialog_title,
            width=540,
            resizable=False
        )
        sd_content_dialog_finish(self)

    def get_duration(self):

        for duration, button in self.duration_buttons.items():
            if button.get_active():
                return duration

        return DEFAULT_DURATION

    def on_switch_changed(self, *_args):
        """A ban needs at least messages or downloads."""

        self.ban_button.set_sensitive(
            self.switches["hide_messages"].get_active() or self.switches["block_downloads"].get_active())

    def on_ban(self, *_args):

        core.network_filter.ban(
            self.username,
            duration=self.get_duration(),
            note=self.note_entry.get_text().strip() or None,
            hide_messages=self.switches["hide_messages"].get_active(),
            block_downloads=self.switches["block_downloads"].get_active(),
            ban_ip=self.switches["ban_ip"].get_active()
        )
        self.close()

    def on_cancel(self, *_args):
        self.close()


def show_ban_dialog(application, username):
    BanDialog(application, username).present()
