# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Ban dialog.

Choose what to block (messages, downloads or both), for how long, and a note that only you see. Optionally, the IP
address too."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words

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

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=24, margin_end=24,
                          margin_top=12, margin_bottom=24)
        content.add_css_class("sd-ban-dialog")

        title_box = Gtk.Box(spacing=12)
        title_icon = Gtk.Image(icon_name="action-unavailable-symbolic")
        title_icon.add_css_class("error")
        title_box.append(title_icon)
        title_box.append(_label(_("Ban %(user)s") % {"user": username}, css_classes=("title-2",)))
        content.append(title_box)
        content.append(readable_text(_label(
            _("Choose what you want to block. You can choose one or both."), wrap=True)))

        # What to block
        switches_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        switches_box.add_css_class("sd-ban-options")

        for key, icon_name, title, description, active in (
            ("hide_messages", "mail-unread-symbolic", _("I don't want to see their messages"),
             _("Not in rooms or in private messages. On Soulseek, this is called “ignoring”."),
             bool(ban["hide_messages"]) if ban is not None else True),
            ("block_downloads", "folder-download-symbolic", _("They can't download anything from me"),
             _("They won't see your folders in search results or in Browse either."),
             bool(ban["block_downloads"]) if ban is not None else True),
            ("ban_ip", "network-workgroup-symbolic", _("Also ban their IP address"),
             _("So they can't get around it by creating a new account. Careful: it can also affect anyone who shares "
               "their connection."),
             ban is not None and ban["ip_address"] is not None)
        ):
            row = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=4, margin_end=4)
            row.append(sdlayout.first_line_icon(icon_name))
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            text_box.append(_label(title))
            text_box.append(readable_text(_label(description, css_classes=("dim-label",), wrap=True)))
            row.append(text_box)
            switch = Gtk.Switch(active=active, valign=Gtk.Align.CENTER)
            switch.connect("notify::active", self.on_switch_changed)
            row.append(switch)
            self.switches[key] = switch
            switches_box.append(row)

        content.append(switches_box)

        # For how long
        content.append(_label(_("For how long"), css_classes=("heading",)))
        duration_box = Gtk.Box(halign=Gtk.Align.START)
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

        content.append(duration_box)

        # Note
        note_title = Gtk.Box(spacing=6)
        note_title.append(_label(_("Note"), css_classes=("heading",)))
        note_title.append(_label(_("only you can see it"), css_classes=("dim-label",)))
        content.append(note_title)
        self.note_entry = Gtk.Entry(
            placeholder_text=_("Why did you ban them? For example: “downloads everything and shares nothing”"),
            max_length=200, text=(ban["note"] or "") if ban is not None else "")
        content.append(self.note_entry)
        content.append(readable_text(_label(
            _("You'll find them in Social › Following, in the ··· menu (“Banned users…”). If the ban has an end "
              "date, it's lifted automatically on that day."), css_classes=("dim-label",), wrap=True)))

        # Buttons
        self.ban_button = Gtk.Button(label=_("Ban"))
        self.ban_button.add_css_class("destructive-action")
        self.ban_button.connect("clicked", self.on_ban)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", self.on_cancel)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=12)
        buttons.append(self.ban_button)
        buttons.append(cancel_button)
        content.append(buttons)

        super().__init__(
            application=application,
            content_box=content,
            default_button=self.ban_button,
            title=_("Ban %(user)s") % {"user": username},
            width=540,
            resizable=False,
            show_title=False
        )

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
